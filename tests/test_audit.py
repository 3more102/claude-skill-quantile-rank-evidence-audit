import decimal
from fractions import Fraction
import importlib.util
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT=Path(__file__).resolve().parents[1]/".claude/skills/quantile-rank-evidence-audit/scripts/audit.py"
spec=importlib.util.spec_from_file_location("quantile",SCRIPT)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
D=decimal.Decimal
MODES={"half-up":decimal.ROUND_HALF_UP,"half-even":decimal.ROUND_HALF_EVEN,"toward-zero":decimal.ROUND_DOWN}
RANKS=("lower_rank","upper_rank","lower_tie_first","lower_tie_last","upper_tie_first","upper_tie_last")

def oracle(samples,p,method,precision,mode):
    # Independently use exact finite Decimal arithmetic and full rank scans
    # rather than Fraction ceil and bisect. Input bounds need <100 digits.
    with decimal.localcontext() as ctx:
        ctx.prec=100
        x=sorted(map(D,samples));prob=D(p);n=len(x)
        if method=="nearest-rank":
            low=high=max(1,math.ceil(prob*n));w=D(0)
        else:
            h=D(1)+(n-1)*prob;low=math.floor(h);high=math.ceil(h);w=h-low
        a,b=x[low-1],x[high-1]
        v=a+(b-a)*w
        lo_tie=[i+1 for i,y in enumerate(x) if y==a]
        hi_tie=[i+1 for i,y in enumerate(x) if y==b]
        ranks=dict(zip(RANKS,[low,high,lo_tie[0],lo_tie[-1],hi_tie[0],hi_tie[-1]]))
        q=v.quantize(D(1).scaleb(-precision),rounding=MODES[mode])
        if not q:q=abs(q)
        def rational(z):
            n,d=z.as_integer_ratio();return {"numerator":str(n),"denominator":str(d)}
        return format(q,"f"),rational(v),rational(w),ranks

def manifest(samples=None,method="type7",precision=2,rounding="half-even",ps=("0.5",)):
    if samples is None:samples=["4","-3","2","2.0","9"]
    out={"samples":samples,"method":method,"precision":precision,"rounding":rounding,"claims":[]}
    for i,p in enumerate(ps):
        q,_,_,ranks=oracle(samples,p,method,precision,rounding)
        out["claims"].append({"id":str(i),"p":p,"reported_quantile":q,**ranks})
    return out

def oracle_report(obj):
    counts={"PASS":0,"FAIL":0,"REVIEW":0};results=[]
    for c in obj["claims"]:
        q,value,w,ranks=oracle(obj["samples"],c["p"],obj["method"],obj["precision"],obj["rounding"])
        missing=[];mismatch=[];reported=c["reported_quantile"]
        if reported is None:missing.append("reported_quantile")
        else:
            if -D(reported).as_tuple().exponent!=obj["precision"]:mismatch.append("reported_quantile_precision")
            if D(reported)!=D(q):mismatch.append("reported_quantile_value")
        for f in RANKS:
            if c[f] is None:missing.append(f)
            elif c[f]!=ranks[f]:mismatch.append(f)
        status="FAIL" if mismatch else "REVIEW" if missing else "PASS"
        counts[status]+=1
        results.append({"id":c["id"],"p":c["p"],"status":status,"reported_quantile":reported,
                       "expected_quantile":q,"exact_quantile":value,"interpolation_weight":w,
                       "expected_ranks":ranks,"missing_fields":missing,"mismatch_fields":mismatch})
    return {"status":"FAIL" if counts["FAIL"] else "REVIEW" if counts["REVIEW"] else "PASS",
            "sample_count":len(obj["samples"]),"method":obj["method"],"precision":obj["precision"],
            "rounding":obj["rounding"],"claim_count":len(obj["claims"]),"counts":counts,"claims":results}

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"manifest.json"
    def call(self,obj):
        raw=obj if isinstance(obj,bytes) else json.dumps(obj).encode()
        self.path.write_bytes(raw)
        r=subprocess.run([sys.executable,str(SCRIPT),str(self.path)],capture_output=True,text=True,timeout=5)
        self.assertEqual(self.path.read_bytes(),raw)
        self.assertEqual(r.stderr,"")
        return r.returncode,json.loads(r.stdout)
    def check(self,obj,code=None):
        status,result=self.call(obj);want=oracle_report(obj)
        self.assertEqual(result,want)
        self.assertEqual(status,{"PASS":0,"FAIL":1,"REVIEW":2}[want["status"]] if code is None else code)
    def invalid(self,obj):
        code,result=self.call(obj);self.assertEqual(code,3);self.assertEqual(result["status"],"INVALID")
        self.assertEqual(set(result),{"status","error"})
    def test_nearest_rank_endpoints(self):self.check(manifest(method="nearest-rank",ps=("0","0.00000001","0.2","0.20000001","1")),0)
    def test_type7_endpoints(self):self.check(manifest(ps=("0","0.00000001","0.25","0.375","1")),0)
    def test_singleton_both_methods(self):
        for method in ("nearest-rank","type7"):
            self.check(manifest(["-3.45"],method,ps=("0","0.51","1")),0)
    def test_full_ties(self):
        self.check(manifest(["1.0","1","1.000"],ps=("0","0.25","0.5","1")),0)
    def test_negative_ties(self):
        self.check(manifest(["-5","-2.0","-2","-2.000","-1"],ps=("0.4","0.5","0.625","0.9")),0)
    def test_signed_zero_equivalence(self):
        d=manifest(["-0.0","0","-0","1"],ps=("0.5",));d["claims"][0]["reported_quantile"]="-0.00";self.check(d,0)
    def test_interpolation_through_zero(self):
        self.check(manifest(["-2.1","0.9"],ps=("0.5","0.7")),0)
    def test_negative_half_up(self):self.check(manifest(["-1.25"],precision=1,rounding="half-up"),0)
    def test_negative_half_even(self):self.check(manifest(["-1.25","-1.35"],precision=1,rounding="half-even",ps=("0","1")),0)
    def test_positive_half_modes(self):
        for mode in MODES:self.check(manifest(["1.25","1.35"],precision=1,rounding=mode,ps=("0","1")),0)
    def test_toward_zero_negative(self):self.check(manifest(["-1.99"],precision=1,rounding="toward-zero"),0)
    def test_precision_zero_and_carry(self):
        self.check(manifest(["999999999999999999.99999999"],precision=0,rounding="half-up"),0)
        self.check(manifest(["-999999999999999999.99999999"],precision=0,rounding="half-up"),0)
    def test_precision_eight(self):self.check(manifest(["-2.12345678","2.12345678"],precision=8,ps=("0.00000001","0.99999999")),0)
    def test_rank_mismatch_with_tied_value(self):
        d=manifest();d["claims"][0]["lower_rank"]=2;self.check(d,1)
    def test_tie_first_last_mismatch(self):
        d=manifest();d["claims"][0]["lower_tie_first"]=3;d["claims"][0]["upper_tie_last"]=4;self.check(d,1)
    def test_out_of_sample_positive_rank_is_contradiction(self):
        d=manifest();d["claims"][0]["upper_rank"]=10000;self.check(d,1)
    def test_precision_only_mismatch(self):
        d=manifest();d["claims"][0]["reported_quantile"]="2";self.check(d,1)
    def test_value_only_mismatch(self):
        d=manifest();d["claims"][0]["reported_quantile"]="2.01";self.check(d,1)
    def test_both_value_scale_mismatch(self):
        d=manifest();d["claims"][0]["reported_quantile"]="3";self.check(d,1)
    def test_null_claims_review(self):
        d=manifest();c=d["claims"][0]
        for f in ("reported_quantile",*RANKS):c[f]=None
        self.check(d,2)
    def test_missing_and_contradiction(self):
        d=manifest();d["claims"][0]["reported_quantile"]=None;d["claims"][0]["upper_rank"]=1;self.check(d,1)
    def test_aggregate_priority(self):
        d=manifest(ps=("0","0.5","1"));d["claims"][1]["lower_rank"]=None
        self.check(d,2);d["claims"][2]["reported_quantile"]="1";self.check(d,1)
    def test_same_p_multiple_claims(self):self.check(manifest(ps=("0.5","0.5")),0)
    def test_large_sample_bound(self):
        d=manifest(["-1"]*5000+["2"]*5000,ps=("0","0.5","1"));self.check(d,0)
    def test_exhaustive_reference_grid(self):
        for samples in (["-2","-1","0","1","2"],["1","1","2"],["-0.25","-0.25","0.5","0.75"],["4"]):
            ordered=sorted(map(Fraction,samples))
            for p_int in range(101):
                p=f"{p_int//100}.{p_int%100:02d}"
                for method in ("nearest-rank","type7"):
                    v,w,r=mod.reference(ordered,Fraction(p),method)
                    for precision in (0,1,2,8):
                        for mode in MODES:
                            q,value,weight,ranks=oracle(samples,p,method,precision,mode)
                            self.assertEqual((mod.round_signed(v,precision,mode),mod.rational(v),mod.rational(w),r),(q,value,weight,ranks))
    def test_seeded_cli_oracle(self):
        rng=random.Random(368112)
        for i in range(120):
            samples=[f"{rng.randrange(-100,101)/8:.3f}" for _ in range(rng.randrange(1,20))]
            # Repeat an existing value in an alternative decimal spelling.
            samples.append(samples[0]+"0")
            ps=tuple(f"{rng.randrange(100001)/100000:.5f}" for _ in range(rng.randrange(1,8)))
            d=manifest(samples,rng.choice(["nearest-rank","type7"]),rng.randrange(9),rng.choice(list(MODES)),ps)
            for c in d["claims"]:
                kind=rng.randrange(5)
                if kind==0:c[rng.choice(RANKS)]=None
                elif kind==1:c[rng.choice(RANKS)]=10000
                elif kind==2:c["reported_quantile"]="0"
                elif kind==3:c["reported_quantile"]=None
            with self.subTest(i=i):self.check(d)
    def test_invalid_structure(self):
        d=manifest();d["claims"]*=2
        cases=[None,[],{},True,d,dict(manifest(),samples=[]),dict(manifest(),claims=[]),
              dict(manifest(),precision=True),dict(manifest(),precision=9),dict(manifest(),precision=2.0),
              dict(manifest(),method="linear"),dict(manifest(),rounding="floor"),dict(manifest(),extra=1)]
        for x in cases:
            with self.subTest(x=x):self.invalid(x)
        d=manifest();del d["claims"][0]["upper_rank"];self.invalid(d)
    def test_invalid_sample_shapes(self):
        for bad in [1,True,None,[],{},"","01","-01","+1",".1","1.","1e2","NaN","Infinity",
                    "0.123456789"," 1","1 ","1\n","١","9"*19,"-0.000000000"]:
            d=manifest();d["samples"][0]=bad
            with self.subTest(bad=bad):self.invalid(d)
    def test_invalid_claim_shapes(self):
        for key,value in [("p","-0"),("p","-0.1"),("p","1.01"),("p",0),("p","01"),
                          ("reported_quantile",2),("reported_quantile","9"*20),("reported_quantile","1.234567890"),
                          ("lower_rank",True),("upper_rank",0),("upper_tie_last",10001),
                          ("lower_tie_first",1.0),("id","bad space"),("extra",None)]:
            d=manifest();d["claims"][0][key]=value
            with self.subTest(key=key,value=value):self.invalid(d)
    def test_invalid_json(self):
        for raw in [b'\xff',b'{',b'NaN',b'1e0',b'Infinity',b'['*10000+b']'*10000,
                    b'{"x":true,"x":false}',b'{"x":true,"\\u0078":false}',b'9'*10000,b'{}'+b' '*mod.MAX_BYTES]:
            with self.subTest(raw=raw[:20]):self.invalid(raw)
    def test_limits(self):
        d=manifest();d["samples"]=["0"]*(mod.MAX_SAMPLES+1);self.invalid(d)
        d=manifest();c=d["claims"][0];d["claims"]=[dict(c,id=str(i)) for i in range(mod.MAX_CLAIMS+1)];self.invalid(d)
    def test_stable_read(self):
        self.path.write_bytes(b'{}');self.assertEqual(mod.read_stable(self.path),b'{}')
    def test_symlink(self):
        real=self.path.with_suffix(".real");real.write_bytes(b'{}');self.path.symlink_to(real)
        with self.assertRaises(mod.Invalid):mod.read_stable(self.path)
    def test_fifo(self):
        os.mkfifo(self.path)
        with self.assertRaises(mod.Invalid):mod.read_stable(self.path)
    def test_directory(self):
        self.path.mkdir()
        with self.assertRaises(mod.Invalid):mod.read_stable(self.path)
    def test_replace_before_open(self):
        self.path.write_bytes(b'{}');replacement=self.path.with_suffix(".new");replacement.write_bytes(b'{}')
        real=os.open
        def raced(path,flags):
            os.replace(replacement,path);return real(path,flags)
        with patch.object(mod.os,"open",side_effect=raced):
            with self.assertRaises(mod.Invalid):mod.read_stable(self.path)
    def test_modify_during_read(self):
        self.path.write_bytes(b'{}');real=os.read
        def raced(fd,n):
            data=real(fd,n)
            if data:self.path.write_bytes(b'[]')
            return data
        with patch.object(mod.os,"read",side_effect=raced):
            with self.assertRaises(mod.Invalid):mod.read_stable(self.path)
    def test_replace_final(self):
        self.path.write_bytes(b'{}');replacement=self.path.with_suffix(".new");replacement.write_bytes(b'{}')
        real=os.read
        def raced(fd,n):
            data=real(fd,n)
            if not data:os.replace(replacement,self.path)
            return data
        with patch.object(mod.os,"read",side_effect=raced):
            with self.assertRaises(mod.Invalid):mod.read_stable(self.path)
    def test_length_mismatch(self):
        self.path.write_bytes(b'{}')
        with patch.object(mod.os,"read",return_value=b''):
            with self.assertRaises(mod.Invalid):mod.read_stable(self.path)
    def test_flags(self):
        self.path.write_bytes(b'{}')
        with patch.object(mod.os,"open",wraps=os.open) as x:
            mod.read_stable(self.path);self.assertEqual(x.call_args.args[1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    def test_unreadable_no_path_echo(self):
        p=subprocess.run([sys.executable,str(SCRIPT),str(self.path)],capture_output=True,text=True,timeout=5)
        self.assertEqual(p.returncode,3);self.assertNotIn(str(self.path),p.stdout)

if __name__=="__main__":unittest.main()
