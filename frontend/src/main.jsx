import React, { useState, useEffect, useRef, useCallback } from 'react'
import { createRoot } from 'react-dom/client'
import { Layers3, LogOut, ShoppingBag, X, RefreshCw, ArrowRight } from 'lucide-react'
import { api, orderNo, pretty } from './api'
import { Shop, Cart } from './Shop'
import Orders from './Orders'
import Inventory, { Ledger } from './Inventory'
import './styles.css'

function Brand(){
  return <span className="brand"><Layers3 size={29} strokeWidth={2.5}/>aisle</span>
}

function Login({submit,close,busy,error}) {
  const [signup,setSignup]=useState(false), [name,setName]=useState('buyer')
  const dialog=useRef()
  useEffect(()=>{
    const element=dialog.current
    if(typeof element.showModal==='function')element.showModal()
    else element.setAttribute('open','')
  },[])
  return <dialog ref={dialog} onCancel={close} aria-label="Account">
    <form className="stack" onSubmit={e=>{
      e.preventDefault()
      submit(signup?'signup':'login',{username:name,password:new FormData(e.currentTarget).get('password')})
    }}>
      <div className="row between"><Brand/><button type="button" aria-label="Close dialog" onClick={close}><X size={17}/></button></div>
      <h2>{signup?'Create a buyer account':'Sign in to Aisle'}</h2>
      {!signup && <nav aria-label="Demo users">{['buyer','buyer2','manager'].map(n=>
        <button type="button" key={n} aria-pressed={n===name} onClick={()=>setName(n)}>{n}</button>)}</nav>}
      <label>Username<input autoComplete="username" value={name} onChange={e=>setName(e.target.value)}
        required minLength={3} maxLength={32}/></label>
      <label>Password<input name="password" type="password" autoComplete={signup?'new-password':'current-password'}
        placeholder="10–128 characters" required minLength={10} maxLength={128}/></label>
      {!signup && <small>Use the demo password set during local setup. The manager handles inventory and fulfilment.</small>}
      {error && <p role="alert" className="warn">{error}</p>}
      <button className="primary" disabled={busy}>{signup?'Register':'Continue'} <ArrowRight size={17}/></button>
      <button type="button" disabled={busy} onClick={()=>{setSignup(!signup);setName(signup?'buyer':'')}}>
        {signup?'Use an existing account':'Create a buyer account'}</button>
    </form>
  </dialog>
}

const cartKey=name=>'aisle-cart-v1-'+name
function readCart(name) {
  try {
    const data=JSON.parse(localStorage.getItem(cartKey(name)))
    if(data?.key && Array.isArray(data.items))return data
  }catch { /* Storage is optional. */ }
  return {key:crypto.randomUUID(),items:[]}
}

export function App(){
  const [session,setSession]=useState(),[page,setPage]=useState('Shop'),[login,setLogin]=useState(false)
  const [cart,setCart]=useState({items:[]}),[orders,setOrders]=useState(null),[inventory,setInventory]=useState(null)
  const [error,setError]=useState(''),[notice,notify]=useState(''),[busy,setBusy]=useState(false)
  const [revision,revise]=useState(0)
  const request=useRef(0),pending=useRef(null)
  const user=session?.user, staff=user?.staff
  const pages=staff?['Inventory','Fulfilment','Movements']:['Shop','Orders','Cart']
  function saveCart(next,name=user?.name){
    const value={items:next,key:crypto.randomUUID()}
    setCart(value)
    try {localStorage.setItem(cartKey(name),JSON.stringify(value))}catch { /* Memory-only cart. */ }
  }
  const accept=useCallback(data=>{
    request.current++
    setSession(data);setOrders(null);setInventory(null);setError('')
    setPage(data.user?.staff?'Inventory':'Shop')
    const saved=data.user && !data.user.staff ? readCart(data.user.name) : {items:[]}
    setCart(saved)
    if(pending.current && data.user && !data.user.staff) {
      if(!saved.items.some(i=>i.id===pending.current.id)){
        saveCart([...saved.items,{...pending.current,quantity:1}],data.user.name)
      }
      setPage('Cart')
    }
    pending.current=null
    setLogin(false)
  },[])
  const bootstrap=useCallback(()=>api('session').then(accept).catch(e=>setError(e.message)),[accept])
  useEffect(()=>{bootstrap()},[bootstrap])
  const refresh=useCallback(async()=>{
    if(!user || page==='Shop' || page==='Cart')return
    const serial=++request.current
    try {
      const inv=page==='Inventory'||page==='Movements'
      const result=await api(inv?'inventory':'orders')
      if(serial!==request.current)return
      if(inv)setInventory(result)
      else setOrders(result.orders)
    }catch(e) {
      if(serial!==request.current)return
      if(e.status===401)bootstrap()
      else setError(e.message)
    }
  },[user,page,bootstrap])
  useEffect(()=>{
    refresh()
    const timer=setInterval(refresh,5000)
    return ()=>{clearInterval(timer);request.current++}
  },[refresh,revision])
  useEffect(()=>{
    if(!notice)return
    const id=setTimeout(()=>notify(''),3800)
    return ()=>clearTimeout(id)
  },[notice])
  function go(next){
    setError('')
    if(!user && next!=='Shop'){pending.current=null;setLogin(true);return}
    setPage(next)
  }
  async function write(path,body,key){
    if(busy)return
    setBusy(true);setError('');notify('')
    try {
      const result=await api(path,{body,csrf:session.csrf,key})
      if(!['login','signup','logout'].includes(path))revise(n=>n+1)
      return result
    }catch(e){
      if(e.status===401 && path!=='login')await bootstrap()
      if(e.status===409)revise(n=>n+1)
      setError(e.message)
    }finally{setBusy(false)}
  }
  async function auth(path,body){
    const data=await write(path,body)
    if(data)accept(data)
  }
  function change(item,quantity) {
    const others=cart.items.filter(p=>p.id!==item.id)
    saveCart(quantity ? (cart.items.some(p=>p.id===item.id)
      ? cart.items.map(p=>p.id===item.id?{...p,quantity}:p)
      : [...others,{...item,quantity}]) : others)
    setError('')
  }
  async function checkout(){
    const items=cart.items.map(p=>({product:p.id,quantity:p.quantity}))
    const data=await write('checkout',{items},cart.key)
    if(!data)return false
    saveCart([]);setOrders(null);go('Orders')
    notify(orderNo(data.order.id)+' · '+pretty(data.order.status))
    return true
  }
  async function update(id,action){
    const result=await write('orders/'+id,{action})
    if(result){
      setOrders(before=>before.map(o=>o.id===id?result.order:o))
      notify(orderNo(id)+' · '+pretty(result.order.status))
    }
  }
  async function move(body){
    if(await write('inventory/move',body)){
      notify(body.destination?'Transfer recorded':'Stock added')
      return true
    }
  }
  const signIn=(product=null)=>{setError('');pending.current=product;setLogin(true)}
  if(!session)return <main className="empty">{error || 'Opening the store…'}
    {error && <button onClick={bootstrap}>Reconnect</button>}</main>
  const count=cart.items.reduce((n,i)=>n+i.quantity,0)
  return <>
    <header><div className="width top">
      <Brand/>
      <nav aria-label="Main navigation">{pages.map(p=><button key={p} disabled={busy} onClick={()=>go(p)}
        aria-current={page===p?'page':undefined}>{p==='Cart'&&<ShoppingBag size={16}/>}
        {p}{p==='Cart' && count>0 && <span className="count">{count}</span>}</button>)}</nav>
      <div className="account row">{user ? <><span>{user.name}</span>
        <button aria-label="Sign out" disabled={busy} onClick={()=>auth('logout',{})}><LogOut size={17}/></button></>
        : <button className="primary" onClick={()=>signIn()}>Sign in</button>}</div>
    </div></header>
    <div className="banner">Demo store · Simulated payments and fulfilment</div>
    <main className="width stack">
      {error && !login && <div role="alert" className="error">{error}
        <button onClick={()=>{setError('');revise(v=>v+1)}}><RefreshCw size={15}/>Refresh</button></div>}
      {notice && <div role="status" className="notice">{notice}</div>}
      {page==='Shop' && <Shop {...{cart:cart.items,change,revision,user,signIn}} openCart={()=>go('Cart')}/>}
      {page==='Cart' && <Cart {...{cart:cart.items,change,checkout,busy,hold:session.hold_minutes}} shop={()=>go('Shop')}/>}
      {['Orders','Fulfilment'].includes(page) && (orders ? <Orders {...{orders,staff,update,busy}}/> : <p>Loading orders…</p>)}
      {['Inventory','Movements'].includes(page) && (!inventory ? <p>Loading stock…</p> :
        page==='Inventory' ? <Inventory stock={inventory.stock} submit={move} busy={busy}/> :
          <Ledger movements={inventory.movements}/>)}
    </main>
    <footer className="width">Aisle Supply Co. &nbsp; / &nbsp; Hyderabad, Bengaluru &amp; Chennai</footer>
    {login && <Login submit={auth} error={error} busy={busy}
      close={()=>{setLogin(false);setError('');pending.current=null}}/>}
  </>
}
