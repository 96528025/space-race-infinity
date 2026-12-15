import sr,time,sys
site=sys.argv[1]
while True:
    try:
        w=sr.get('/v1/company/whoami')[1]
        t=sr.get('/v1/company/telemetry?compact=0')[1]
        p=t['earth_pads'].get(site); bw=p['dish_bandwidth_mbps'] if p else -1
        print(w['tick'],'bw',bw,'cash',round(w['cash_usd']),flush=True)
        if bw>=450: break
        need=910000 if bw<0 else 255000
        if w['cash_usd']>=need:
            print(sr.post('/v1/company/actions',{'actions':[{'kind':'build_earth_pad','spaceport_id':site,'with_ground_dish':True}]}),flush=True)
            time.sleep(10)
    except Exception as e: print('err',e,flush=True)
    time.sleep(12)
