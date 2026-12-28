"""Independent quantile audit. Decimal stable sorting and explicit order statistics."""
import json, tempfile, subprocess, sys, pathlib, random, collections
from fractions import Fraction
from decimal import Decimal as D, ROUND_HALF_UP, ROUND_HALF_EVEN, ROUND_DOWN, localcontext, ROUND_CEILING, ROUND_FLOOR
helper=pathlib.Path(sys.argv[1]).resolve();counts=collections.Counter();records=[]
rounds={'half-up':ROUND_HALF_UP,'half-even':ROUND_HALF_EVEN,'toward-zero':ROUND_DOWN}
def data(seed,kind):
    rng=random.Random(seed); n=1+seed%9
    # Deliberate duplicate groups, signed decimal samples and lexical equivalents.
    samples=[D(rng.randrange(-6,7))/D(4) for _ in range(n)]
    if seed%3==0:samples[0]=D('-0.00')
    if n>=3:samples[-1]=samples[0]
    rng.shuffle(samples)
    method='nearest-rank' if seed%2==0 else 'type7'
    precision=seed%9; rounding=list(rounds)[(seed//3)%3]
    probabilities=[D(0),D(1),D('0.5'),D('0.125'),D('0.875')]
    vals=sorted(samples);claims=[];expected=[]
    for j,p in enumerate(probabilities):
        if method=='nearest-rank':
            lower=upper=max(1,int((p*n).to_integral_value(rounding=ROUND_CEILING))); v=vals[lower-1]; weight=D(0)
        else:
            h=D(1)+D(n-1)*p;lower=int(h.to_integral_value(rounding=ROUND_FLOOR));upper=int(h.to_integral_value(rounding=ROUND_CEILING))
            weight=h-lower; v=vals[lower-1]+weight*(vals[upper-1]-vals[lower-1])
        def tie(rank):
            r=vals[rank-1]; return [i+1 for i,x in enumerate(vals) if x==r]
        lt,ut=tie(lower),tie(upper)
        s=format(v.quantize(D(1).scaleb(-precision),rounding=rounds[rounding]),f'.{precision}f')
        if D(s)==0:s=format(D(0),f'.{precision}f')
        claim={'id':f'q{j}','p':format(p,'f'),'reported_quantile':s,'lower_rank':lower,'upper_rank':upper,'lower_tie_first':min(lt),'lower_tie_last':max(lt),'upper_tie_first':min(ut),'upper_tie_last':max(ut)}
        expected.append((dict(claim),Fraction(v),Fraction(weight)));claims.append(claim)
    if kind==1: claims[0]['reported_quantile']=format(D(claims[0]['reported_quantile'])+D(1),f'.{precision}f')
    if kind==2: claims[1]['lower_rank']=n+1
    if kind==3: claims[2]['upper_tie_last']=n+1
    if kind==4: claims[3]['reported_quantile'] = claims[3]['reported_quantile'][:-1] if precision==8 else claims[3]['reported_quantile'] + ('0' if precision else '.0')
    if kind==5: claims[4]['upper_rank']=None
    return {'samples':[format(v,'f') for v in samples],'method':method,'precision':precision,'rounding':rounding,'claims':claims},expected
with tempfile.TemporaryDirectory() as d:
    path=pathlib.Path(d)/'quantiles.json'
    for seed in range(40):
        for kind in range(6):
            obj,expected=data(seed,kind);path.write_text(json.dumps(obj))
            def run():
                r=subprocess.run([sys.executable,str(helper),str(path)],capture_output=True,text=True);return r.returncode,r.stdout,r.stderr
            a=run();b=run();assert a==b,(seed,kind,a,b)
            rc,out,err=a;actual=json.loads(out)
            status='PASS' if kind==0 else 'REVIEW' if kind==5 else 'FAIL'
            assert actual['status']==status,(seed,kind,actual)
            assert rc=={'PASS':0,'FAIL':1,'REVIEW':2}[status],(seed,kind,rc)
            assert actual['sample_count']==len(obj['samples']) and actual['claim_count']==len(expected)
            assert actual['method']==obj['method'] and actual['precision']==obj['precision'] and actual['rounding']==obj['rounding']
            rowcounts=collections.Counter()
            for got,(want,v,w),claim in zip(actual['claims'],expected,obj['claims']):
                assert got['id']==want['id']
                assert D(got['p'])==D(want['p'])
                assert got['reported_quantile']==claim['reported_quantile']
                assert D(got['expected_quantile'])==D(want['reported_quantile'])
                assert len(got['expected_quantile'].partition('.')[2])==obj['precision']
                rat=lambda x:Fraction(int(x['numerator']),int(x['denominator']))
                assert rat(got['exact_quantile'])==v and rat(got['interpolation_weight'])==w
                ranks=[k for k in want if k not in ('id','p','reported_quantile')]
                assert got['expected_ranks']=={k:want[k] for k in ranks}
                missing=[k for k in ['reported_quantile']+ranks if claim[k] is None]
                mismatch=[]
                if claim['reported_quantile'] is not None:
                    if len(claim['reported_quantile'].partition('.')[2])!=obj['precision']:mismatch.append('reported_quantile_precision')
                    if D(claim['reported_quantile'])!=D(want['reported_quantile']):mismatch.append('reported_quantile_value')
                mismatch.extend(k for k in ranks if claim[k] is not None and claim[k]!=want[k])
                assert got['missing_fields']==missing and got['mismatch_fields']==mismatch,(got,missing,mismatch)
                rowstatus='FAIL' if mismatch else 'REVIEW' if missing else 'PASS'
                assert got['status']==rowstatus
                rowcounts[rowstatus]+=1
            assert actual['counts']=={k:rowcounts[k] for k in ('PASS','FAIL','REVIEW')}
            counts[status]+=1;records.append([seed,kind,actual])
print(json.dumps({'cases':len(records),'repeat_calls':len(records),'counts':counts},sort_keys=True))
