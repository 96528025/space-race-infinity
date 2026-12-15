import sr,time
while True:
    try:
        w=sr.get('/v1/company/whoami')[1]
        t=sr.get('/v1/company/telemetry?compact=1')[1]
        debt=t['score']['credit_debt']; cash=w['cash_usd']
        print(w['tick'],'debt',round(debt),'cash',round(cash),flush=True)
        if debt<1000: break
        if cash>300000:
            amt=int(min(debt+1,cash-150000))
            print(sr.post('/v1/company/actions',{'actions':[{'kind':'repay_credit','amount':amt}]}),flush=True)
    except Exception as e: print('err',e,flush=True)
    time.sleep(30)
