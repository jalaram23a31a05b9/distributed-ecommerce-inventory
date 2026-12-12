import React, { useEffect, useState } from 'react'
import { Search, Plus, Minus, PackageCheck, ArrowRight, ShoppingBag, Trash2 } from 'lucide-react'
import { api, money } from './api'

export function ProductImage({item}) {
  const x=(item.image%3)*50, y=Math.floor(item.image/3)*50
  return <span className="photo" role="img" aria-label={item.name}
    style={{backgroundPosition:x+'% '+y+'%'}}/>
}

export function Shop({cart, change, openCart, revision, user, signIn}) {
  const [search,setSearch]=useState(''), [category,setCategory]=useState('')
  const [sort,setSort]=useState('featured'), [data,setData]=useState(null)
  const [loading,setLoading]=useState(true), [error,setError]=useState('')
  const [retry,setRetry]=useState(0)
  useEffect(()=>{
    const control = new AbortController()
    let current = 0
    async function load() {
      const seq = ++current
      try {
        const params=new URLSearchParams({q:search,category})
        const result=await api('products?'+params,{signal:control.signal})
        if(seq===current){setData(result);setError('')}
      } catch(err) {
        if(err.name!=='AbortError' && seq===current)setError(err.message)
      } finally {if(!control.signal.aborted && seq===current)setLoading(false)}
    }
    setLoading(true)
    const timer=setTimeout(load,search ? 220 : 0)
    const poll=setInterval(load,15000)
    return ()=>{control.abort();clearTimeout(timer);clearInterval(poll)}
  },[search,category,revision,retry])
  const rows=[...(data?.products||[])]
  if(sort==='low')rows.sort((a,b)=>a.price-b.price)
  if(sort==='high')rows.sort((a,b)=>b.price-a.price)
  if(sort==='available')rows.sort((a,b)=>b.available-a.available)
  return <>
    <section className="shopHead">
      <div><span className="eyebrow">AISLE SUPPLY CO.</span><h1>Everyday essentials</h1></div>
      <label className="search"><Search size={19}/><input type="search" aria-label="Search products"
        value={search} maxLength={80} onChange={e=>setSearch(e.target.value)}
        placeholder="Search products, colours or SKU"/></label>
    </section>
    <div className="row between wrap filters">
      <nav aria-label="Product categories">{['','Travel','Desk','Tech'].map(c=>
        <button key={c} aria-pressed={category===c} onClick={()=>setCategory(c)}>{c||'All products'}</button>)}</nav>
      <select aria-label="Sort products" value={sort} onChange={e=>setSort(e.target.value)}>
        <option value="featured">Featured</option><option value="low">Price, low to high</option>
        <option value="high">Price, high to low</option><option value="available">Most available</option>
      </select>
    </div>
    {error ? <div role="alert" className="error">{error}<button onClick={()=>setRetry(v=>v+1)}>Retry</button></div>
      : loading ? <p className="empty" role="status">Searching the catalog…</p>
      : rows.length ? <div className="grid">{rows.map(p=>{
        const qty=cart.find(i=>i.id===p.id)?.quantity||0
        return <article key={p.id} className="card">
          <div className="imageBox"><ProductImage item={p}/>
            {p.available<=3 && <span className="flag">{p.available ? 'Only '+p.available+' left' : 'Sold out'}</span>}</div>
          <section>
            <div className="row between"><small>{p.category} / {p.sku}</small>
              <span className="units">{p.available} available</span></div>
            <h2>{p.name}</h2><p>{p.description}</p>
            <div className="row between bottom"><b className="price">{money(p.price)}</b>
              {qty ? <button className="muted" onClick={openCart}><ShoppingBag size={15}/>{qty} in cart</button>
                : <button disabled={!p.available} className="primary add" aria-label={'Add '+p.name+' to cart'}
                  onClick={()=>user ? change(p,1) : signIn(p)}><Plus size={17}/> Add</button>}
            </div>
          </section>
        </article>
      })}</div> : <div className="empty"><h2>No products found</h2>
        <button onClick={()=>{setCategory('');setSearch('')}}>Clear filters</button></div>}
    {data && <div className="cache">Catalog cache · {data.cache} &nbsp; / &nbsp; Availability from PostgreSQL</div>}
  </>
}

export function Cart({cart,change,checkout,busy,hold,shop}) {
  const [stock,setStock]=useState(null), [error,setError]=useState('')
  const [retry,setRetry]=useState(0)
  useEffect(()=>{
    let active=true
    async function read(){
      try {
        const d=await api('products')
        if(active){setStock(d.products);setError('')}
      }catch(err){if(active)setError(err.message)}
    }
    read()
    const timer=setInterval(read,10000)
    return ()=>{active=false;clearInterval(timer)}
  },[retry])
  const items=cart.map(c=>({...c,available:0,...stock?.find(p=>p.id===c.id)}))
  const total=items.reduce((sum,p)=>sum+p.quantity*p.price,0)
  const conflict=stock && items.some(p=>p.quantity>p.available)
  return <><h1>Your cart</h1>
    {!items.length ? <section className="panel empty"><h2>Your cart is empty</h2>
      <button className="primary" onClick={shop}>Explore products</button></section>
      : <div className="split">
        <section className="panel">
          {items.map(p=><article key={p.id} className="cartLine">
            <ProductImage item={p}/><div className="grow"><h3>{p.name}</h3><p>{money(p.price)} each</p>
              {stock && <small className={p.quantity>p.available ? 'warn' : ''}>{p.available} available</small>}</div>
            <div className="row controls">
              <button disabled={busy||p.quantity<=1} aria-label={'Decrease '+p.name} onClick={()=>change(p,p.quantity-1)}><Minus size={15}/></button>
              <b>{p.quantity}</b>
              <button disabled={busy||!stock||p.quantity>=Math.min(p.available,100)} aria-label={'Increase '+p.name}
                onClick={()=>change(p,p.quantity+1)}><Plus size={15}/></button>
              <button disabled={busy} aria-label={'Remove '+p.name} onClick={()=>change(p,0)}><Trash2 size={16}/></button>
            </div>
          </article>)}
        </section>
        <aside className="panel stack"><h2>Order summary</h2>
          <div className="row between"><span>Total</span><b className="price">{money(total)}</b></div>
          <p>Reserve these items for {hold} minutes. Confirm the demo purchase in Orders.</p>
          <div className="hint"><PackageCheck size={20}/>One order can use multiple warehouses. No real payment or delivery.</div>
          {conflict && <p className="warn">Reduce quantities or remove items that are no longer available.</p>}
          {error && <button onClick={()=>setRetry(x=>x+1)}>Retry inventory check</button>}
          <button className="primary" disabled={busy||!stock||!!error||conflict}
            onClick={async()=>{if(!await checkout())setRetry(x=>x+1)}}>
            Reserve order <ArrowRight size={17}/></button>
        </aside>
      </div>}
  </>
}
