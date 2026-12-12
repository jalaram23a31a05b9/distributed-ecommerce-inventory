import React,{ useState } from 'react'
import { ArrowRightLeft, Boxes, PackagePlus, Search } from 'lucide-react'
import { orderNo,pretty,time } from './api'

export function Ledger({movements}) {
  const [query,setQuery]=useState('')
  const rows=movements.filter(m=>[m.warehouse,m.action,m.actor,m.sku,m.order?orderNo(m.order):'',m.reference]
    .join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const signed=value=>value>0?'+'+value:String(value)
  return <>
    <div className="row between wrap"><div><h1>Stock movements</h1><p>Latest 150 entries across all warehouses.</p></div>
      <label className="search"><Search size={18}/><input aria-label="Search movements" placeholder="SKU, warehouse or reference"
        value={query} onChange={e=>setQuery(e.target.value)}/></label>
    </div>
    <section className="panel scroll">
      <table><thead><tr>{['Time','SKU','Warehouse','Action','On hand Δ','Held Δ','Balance / Held','Reference','By'].map(x=><th key={x}>{x}</th>)}</tr></thead>
        <tbody>{rows.map(m=><tr key={m.id}>
          <td>{time(m.at)}</td><td>{m.sku}</td><td>{m.warehouse}</td><td>{pretty(m.action).replace('_',' ')}</td>
          <td>{signed(m.delta)}</td><td>{signed(m.held_delta)}</td><td>{m.on_hand} / {m.held}</td>
          <td title={m.reference||''}>{m.order ? orderNo(m.order) : m.reference?.slice(0,8)||'—'}</td><td>{m.actor}</td>
        </tr>)}</tbody>
      </table>
      {!rows.length && <p className="empty">No matching movements.</p>}
    </section>
  </>
}

function StockForm({item,stock,busy,submit}) {
  const [mode,setMode]=useState('restock'), [qty,setQty]=useState('1')
  const others=stock.filter(s=>s.sku===item.sku && s.id!==item.id)
  const transfer=mode==='transfer'
  async function commit(e) {
    e.preventDefault()
    const body={stock:item.id,quantity:Number(qty)}
    if(transfer)body.destination=Number(new FormData(e.currentTarget).get('destination'))
    if(await submit(body))setQty('1')
  }
  return <form className="panel stack" onSubmit={commit}>
    <div><small>{item.sku} / {item.warehouse}</small><h2>{item.name}</h2></div>
    <div className="row between"><span>Free units</span><b className="price">{item.available}</b></div>
    <nav aria-label="Stock operation">
      <button type="button" aria-pressed={!transfer} onClick={()=>setMode('restock')}><PackagePlus size={16}/>Restock</button>
      <button type="button" aria-pressed={transfer} onClick={()=>setMode('transfer')}><ArrowRightLeft size={16}/>Transfer</button>
    </nav>
    {transfer && <label>Destination<select name="destination" required>
      {others.map(s=><option value={s.id} key={s.id}>{s.warehouse} ({s.available} free)</option>)}
    </select></label>}
    <label>Quantity<input type="number" required min={1} max={transfer ? Math.min(100000,item.available) : 100000}
      value={qty} onChange={e=>setQty(e.target.value)}/></label>
    {transfer && <p>Units on hold stay at this warehouse.</p>}
    <button disabled={busy || (transfer && Number(qty)>item.available)} className="primary">
      {transfer?'Transfer units':'Add stock'}</button>
  </form>
}

export default function Inventory({stock,submit,busy}) {
  const [query,search]=useState(''), [location,choose]=useState(''), [selected,select]=useState(null)
  const [low,toggle]=useState(false)
  const warehouses=[...new Set(stock.map(s=>s.warehouse))]
  const filtered=stock.filter(s=>(!location||s.warehouse===location) &&
    (s.sku+' '+s.name).toLowerCase().includes(query.trim().toLowerCase()))
  const rows=filtered.filter(s=>!low || s.available<=s.threshold)
  const item=rows.find(s=>s.id===selected)||rows[0]
  const sum=key=>filtered.reduce((n,s)=>n+s[key],0)
  return <>
    <div className="row between wrap"><div><span className="eyebrow">WAREHOUSE OPERATIONS</span><h1>Inventory</h1></div>
      <select aria-label="Warehouse" value={location} onChange={e=>choose(e.target.value)}>
        <option value="">All warehouses</option>{warehouses.map(w=><option key={w}>{w}</option>)}
      </select>
    </div>
    <section className="stats">{[['On hand',sum('on_hand')],['Held',sum('held')],['Available',sum('available')],
      ['Low stock rows',filtered.filter(s=>s.available<=s.threshold).length]].map(([title,value])=>
        <div key={title}><small>{title}</small><strong>{value}</strong></div>)}</section>
    <div className="split inventory">
      <section className="panel">
        <div className="row between wrap"><label className="search"><Search size={18}/><input aria-label="Filter inventory"
           value={query} placeholder="Filter by product or SKU" onChange={e=>search(e.target.value)}/></label>
          <button aria-pressed={low} onClick={()=>toggle(!low)}><Boxes size={16}/>Low stock only</button></div>
        <p className="caption">Choose a product and warehouse to restock or transfer units.</p>
        <div className="scroll"><table><thead><tr>{['Product','Warehouse','On hand','Held','Available'].map(t=><th key={t}>{t}</th>)}</tr></thead>
          <tbody>{rows.map(s=><tr key={s.id} className={item.id===s.id?'chosen':''} onClick={()=>select(s.id)}>
            <td><button className="pick" aria-label={'Select '+s.name+' in '+s.warehouse} onClick={()=>select(s.id)}>
              {s.name}</button><small>{s.sku}</small></td><td>{s.warehouse}</td><td>{s.on_hand}</td><td>{s.held}</td>
            <td><span className={'tag '+(s.available<=s.threshold?'HELD':'')}>{s.available}</span></td>
          </tr>)}</tbody>
        </table></div>
        {!rows.length && <p className="empty">No matching stock.</p>}
      </section>
      {item && <StockForm key={item.id} {...{item,stock,busy,submit}}/>}
    </div>
  </>
}
