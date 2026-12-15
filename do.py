import json, sys, time, sr, os
def receipts(after_seq, wait=7):
    time.sleep(wait)
    out=[]
    for l in open("stream.jsonl"):
        p=json.loads(l)
        if p["seq"]>after_seq and p["kind"] in ("action_receipt","command_queued","event","order_fill","flight_playback"):
            out.append(p)
    return out
def lastseq():
    s=0
    if os.path.exists("stream.jsonl"):
        for l in open("stream.jsonl"): s=json.loads(l)["seq"]
    return s
def go(actions, wait=7, maxlen=600):
    a=lastseq()
    s,d=sr.act(actions)
    print("POST",s,d)
    for p in receipts(a,wait):
        dd=p["data"]
        if p["kind"]=="flight_playback": dd={k:v for k,v in dd.items() if not isinstance(v,(list,dict))}
        print(p["tick"],p["kind"],json.dumps(dd)[:maxlen])
