import React, { useEffect,useState } from 'react'
import { Clock, Download, PackageCheck } from 'lucide-react'
import { money,orderNo,pretty,time } from './api'

function Remaining({expires}) {
  const [now,setNow]=useState(Date.now())
  useEffect(()=>{const t=setInterval(()=>setNow(Date.now()),1000); return ()=>clearInterval(t)},[])
  const left=Math.max(0,Math.ceil((Date.parse(expires)-now)/1000))
  return <span className="row timer"><Clock size={15}/>{left ?
    Math.floor(left/60)+'m '+String(left%60).padStart(2,'0')+'s left' : 'Hold ended. Awaiting release.'}</span>
}

export default function Orders({orders,staff,update,busy}) {
  const [filter,choose]=useState('')
  const rows=orders.filter(o=>!filter || o.status===filter)
  return <>
    <div className="row between wrap"><h1>{staff?'Fulfilment':'Your orders'}</h1>
      <select aria-label="Order status" value={filter} onChange={e=>choose(e.target.value)}>
        <option value="">All statuses</option>
        {['HELD','CONFIRMED','SHIPPED','DELIVERED','CANCELLED','EXPIRED'].map(s=>
          <option value={s} key={s}>{pretty(s)}</option>)}
      </select></div>
    {!rows.length && <div className="panel empty">No orders to show.</div>}
    {rows.map(o=>{
      const held=o.status==='HELD', pending=['CONFIRMED','SHIPPED','DELIVERED'].includes(o.status)
      const next=staff && ({CONFIRMED:'ship',SHIPPED:'deliver'})[o.status]
      return <article className="panel stack order" key={o.id}>
        <div className="row between wrap">
          <div><div className="row"><h2>{orderNo(o.id)}</h2><span className={'tag '+o.status}>{pretty(o.status)}</span></div>
            <small>{time(o.created_at)}{staff && ' · '+o.buyer}</small></div>
          <b className="price">{money(o.total)}</b>
        </div>
        <div>{o.items.map((i,k)=><div key={k} className="orderLine">
          <span>{i.name} × {i.qty}</span><span>{i.warehouse}</span><b>{money(i.price*i.qty)}</b>
        </div>)}</div>
        <div className="row between wrap">
          {held && <Remaining expires={o.expires_at}/>}
          {held && !staff && <div className="row wrap">
            <button disabled={busy} onClick={()=>update(o.id,'cancel')}>Release hold</button>
            <button className="primary" disabled={busy} onClick={()=>update(o.id,'confirm')}>Confirm demo order</button></div>}
          {o.receipt ? <a className="row" href={'data:application/json;charset=utf-8,'+
            encodeURIComponent(JSON.stringify(o.receipt,null,2))} download={o.receipt.number+'.json'}>
            <Download size={16}/> Receipt {o.receipt.number}</a> : pending && <small>Preparing receipt…</small>}
          {next && <button className="primary" disabled={busy} onClick={()=>update(o.id,next)}>
            <PackageCheck size={17}/>{next==='ship'?'Mark shipped':'Mark delivered'}</button>}
        </div>
        <details><summary>Order history</summary>
          {o.events.map(e=><p key={e.status}>{time(e.at)} · {pretty(e.status)}</p>)}</details>
      </article>
    })}
  </>
}
