#!/usr/bin/env python3
"""Exact nearest-rank/type-7 quantile evidence audit (read-only POSIX CLI)."""
import argparse
from bisect import bisect_left,bisect_right
from fractions import Fraction
import json
import os
import re
import stat
import sys

MAX_BYTES=1_048_576
MAX_SAMPLES=10_000
MAX_CLAIMS=1_000
MAX_PRECISION=8
ID_PATTERN=re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")
DECIMAL_PATTERN=re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]{1,8})?\Z")
RANK_FIELDS=("lower_rank","upper_rank","lower_tie_first","lower_tie_last","upper_tie_first","upper_tie_last")
MODES=("half-up","half-even","toward-zero")
METHODS=("nearest-rank","type7")
EXIT={"PASS":0,"FAIL":1,"REVIEW":2,"INVALID":3}

class Invalid(ValueError):
    """Malformed or unstable evidence."""

def fingerprint(s):
    return (s.st_dev,s.st_ino,s.st_mode,s.st_size,s.st_mtime_ns,s.st_ctime_ns)

def read_stable(path):
    if not hasattr(os,"O_NOFOLLOW") or not hasattr(os,"O_NONBLOCK"):
        raise Invalid("POSIX nofollow and nonblock flags required")
    before=os.lstat(path)
    if not stat.S_ISREG(before.st_mode) or before.st_size>MAX_BYTES:
        raise Invalid("input must be a bounded regular file, not a symlink")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        opened=os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or fingerprint(before)!=fingerprint(opened):
            raise Invalid("input changed before opening")
        parts=[]
        total=0
        while total<=MAX_BYTES:
            chunk=os.read(fd,min(65536,MAX_BYTES+1-total))
            if not chunk:
                break
            parts.append(chunk)
            total+=len(chunk)
        after=os.fstat(fd)
        final=os.lstat(path)
        if total>MAX_BYTES or total!=opened.st_size or not (
            fingerprint(before)==fingerprint(after)==fingerprint(final)
        ):
            raise Invalid("input changed during reading or exceeded limit")
        return b"".join(parts)
    finally:
        os.close(fd)

def unique_object(pairs):
    obj={}
    for key,value in pairs:
        if key in obj:
            raise Invalid("duplicate JSON key")
        obj[key]=value
    return obj

def bounded_integer(s):
    if len(s)>5:
        raise Invalid("JSON integer outside permitted magnitude")
    n=int(s)
    if not 0<=n<=MAX_SAMPLES:
        raise Invalid("JSON integer outside permitted magnitude")
    return n

def reject_number(_):
    raise Invalid("floats/nonfinite JSON values prohibited")

def parse(raw):
    try:
        return json.loads(raw.decode("utf-8"),object_pairs_hook=unique_object,
                          parse_int=bounded_integer,parse_float=reject_number,
                          parse_constant=reject_number)
    except (UnicodeError,json.JSONDecodeError,RecursionError) as exc:
        raise Invalid("invalid UTF-8 JSON or nesting") from exc

def exact_keys(obj,keys,context):
    if type(obj) is not dict or set(obj)!=set(keys):
        raise Invalid(f"{context}: missing or unexpected keys")

def identifier(value,context):
    if type(value) is not str or ID_PATTERN.fullmatch(value) is None:
        raise Invalid(f"{context}: invalid opaque identifier")
    return value

def decimal(value,context,nonnegative=False,integer_digits=18):
    if (type(value) is not str or len(value)>integer_digits+10 or
        DECIMAL_PATTERN.fullmatch(value) is None or
        len(value.lstrip("-").split(".",1)[0])>integer_digits or
        (nonnegative and value.startswith("-"))):
        raise Invalid(f"{context}: invalid bounded decimal string")
    return Fraction(value)

def optional_rank(value,context):
    if value is None:
        return None
    if type(value) is not int or not 1<=value<=MAX_SAMPLES:
        raise Invalid(f"{context}: rank must be a positive bounded integer or null")
    return value

def rational(value):
    return {"numerator":str(value.numerator),"denominator":str(value.denominator)}

def round_signed(value,p,mode):
    scale=10**p
    scaled=abs(value)*scale
    q,r=divmod(scaled.numerator,scaled.denominator)
    if mode=="half-up" and 2*r>=scaled.denominator:
        q+=1
    elif mode=="half-even" and (2*r>scaled.denominator or (2*r==scaled.denominator and q%2)):
        q+=1
    sign="-" if value<0 and q else ""
    if p==0:
        return sign+str(q)
    integer,frac=divmod(q,scale)
    return f"{sign}{integer}.{frac:0{p}d}"

def reference(sorted_samples,p,method):
    n=len(sorted_samples)
    if method=="nearest-rank":
        rank=p*n
        lower=upper=max(1,(rank.numerator+rank.denominator-1)//rank.denominator)
        weight=Fraction(0)
    else:
        h=1+(n-1)*p
        lower=h.numerator//h.denominator
        upper=(h.numerator+h.denominator-1)//h.denominator
        weight=h-lower
    low=sorted_samples[lower-1]
    high=sorted_samples[upper-1]
    estimate=low+(high-low)*weight
    ranks={"lower_rank":lower,"upper_rank":upper,
           "lower_tie_first":bisect_left(sorted_samples,low)+1,
           "lower_tie_last":bisect_right(sorted_samples,low),
           "upper_tie_first":bisect_left(sorted_samples,high)+1,
           "upper_tie_last":bisect_right(sorted_samples,high)}
    return estimate,weight,ranks

def audit(obj):
    exact_keys(obj,("samples","method","precision","rounding","claims"),"root")
    method=obj["method"];mode=obj["rounding"];precision=obj["precision"]
    if type(method) is not str or method not in METHODS:
        raise Invalid("unsupported quantile method")
    if type(mode) is not str or mode not in MODES:
        raise Invalid("unsupported rounding mode")
    if type(precision) is not int or not 0<=precision<=MAX_PRECISION:
        raise Invalid("precision must be an integer in 0..8")
    sample_values=obj["samples"]
    if type(sample_values) is not list or not 1<=len(sample_values)<=MAX_SAMPLES:
        raise Invalid("samples must be a nonempty bounded array")
    samples=sorted(decimal(x,f"sample row {i}") for i,x in enumerate(sample_values))
    claims=obj["claims"]
    if type(claims) is not list or not 1<=len(claims)<=MAX_CLAIMS:
        raise Invalid("claims must be a nonempty bounded array")
    seen=set();results=[];counts={"PASS":0,"FAIL":0,"REVIEW":0}
    for i,c in enumerate(claims):
        context=f"claim row {i}"
        exact_keys(c,("id","p","reported_quantile",*RANK_FIELDS),context)
        cid=identifier(c["id"],context)
        if cid in seen:
            raise Invalid(f"{context}: duplicate claim identifier")
        seen.add(cid)
        p=decimal(c["p"],context+" probability",nonnegative=True)
        if not 0<=p<=1:
            raise Invalid(f"{context}: probability outside [0,1]")
        value,weight,ranks=reference(samples,p,method)
        expected=round_signed(value,precision,mode)
        missing=[];mismatch=[]
        reported=c["reported_quantile"]
        if reported is None:
            missing.append("reported_quantile")
        else:
            parsed=decimal(reported,context+" reported quantile",integer_digits=19)
            places=len(reported.split(".",1)[1]) if "." in reported else 0
            if places!=precision:
                mismatch.append("reported_quantile_precision")
            if parsed!=Fraction(expected):
                mismatch.append("reported_quantile_value")
        for field in RANK_FIELDS:
            supplied=optional_rank(c[field],context+" "+field)
            if supplied is None:
                missing.append(field)
            elif supplied!=ranks[field]:
                mismatch.append(field)
        status="FAIL" if mismatch else ("REVIEW" if missing else "PASS")
        counts[status]+=1
        results.append({"id":cid,"p":c["p"],"status":status,"reported_quantile":reported,
                        "expected_quantile":expected,"exact_quantile":rational(value),
                        "interpolation_weight":rational(weight),"expected_ranks":ranks,
                        "missing_fields":missing,"mismatch_fields":mismatch})
    status="FAIL" if counts["FAIL"] else ("REVIEW" if counts["REVIEW"] else "PASS")
    return {"status":status,"sample_count":len(samples),"method":method,"precision":precision,
            "rounding":mode,"claim_count":len(claims),"counts":counts,"claims":results}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    args=parser.parse_args()
    try:
        result=audit(parse(read_stable(args.manifest)))
    except Invalid as exc:
        result={"status":"INVALID","error":str(exc)}
    except OSError:
        result={"status":"INVALID","error":"unable to read stable regular input"}
    print(json.dumps(result,indent=2,sort_keys=True,ensure_ascii=True))
    return EXIT[result["status"]]

if __name__=="__main__":
    sys.exit(main())
