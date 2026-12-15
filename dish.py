import sr,time,sys
target=float(sys.argv[1])
while True:
    try:
        w=sr.get('/v1/company/whoami')[1]
        t=sr.get('/v1/company/telemetry?compact=0')[1]
        bw=t['earth_pads']['earth_plesetsk']['dish_bandwidth_mbps']
        print(w['tick'],'bw',bw,'cash',round(w['cash_usd']),flush=True)
        if bw>=target: break
        if w['cash_usd']>=255000:
            print(sr.post('/v1/company/actions',{'actions':[{'kind':'build_earth_pad','spaceport_id':'earth_plesetsk','with_ground_dish':True}]}),flush=True)
    except Exception as e: print('err',e,flush=True)
    time.sleep(12)
