import React from 'react'
import { afterEach,expect,test,vi } from 'vitest'
import { cleanup,fireEvent,render,screen,waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Shop,Cart } from './Shop'
import Inventory from './Inventory'
import Orders from './Orders'

const product={id:1,name:'Field backpack',price:2499,sku:'TR-01',category:'Travel',image:0,available:2}
const stock=['Hyderabad','Chennai'].map((warehouse,i)=>({
  id:i+1,warehouse,sku:product.sku,name:product.name,available:2,held:1,on_hand:3,threshold:3,
}))
function mockCatalog(p) {
  vi.stubGlobal('fetch',vi.fn(async()=>({ok:true,json:async()=>({products:[p],cache:'HIT'})})))
}
const button=name=>screen.getByRole('button',{name})
afterEach(()=>{cleanup();vi.unstubAllGlobals()})

test('catalog search and category reach the server',async()=>{
  mockCatalog(product)
  const add=vi.fn()
  render(<Shop cart={[]} change={add} user={{name:'buyer'}}/>)
  await screen.findByText(product.name)
  await userEvent.click(button('Travel'))
  await userEvent.type(screen.getByLabelText('Search products'),'bag')
  await waitFor(()=>expect(fetch).toHaveBeenCalledWith('/api/products?q=bag&category=Travel',expect.any(Object)))
  await userEvent.click(await screen.findByRole('button',{name:'Add Field backpack to cart'}))
  expect(add).toHaveBeenCalledWith(product,1)
})

test('sold out products cannot be added',async()=>{
  mockCatalog({...product,available:0})
  render(<Shop cart={[]}/>)
  await screen.findByText('Sold out')
  expect(button('Add Field backpack to cart').disabled).toBe(true)
})

test('a cart rechecks current stock before checkout',async()=>{
  mockCatalog({...product,available:1})
  render(<Cart cart={[{...product,quantity:2}]} hold={15}/>)
  await screen.findByText(/Reduce quantities/)
  expect(button('Reserve order').disabled).toBe(true)
})

test('manager cannot transfer held units',async()=>{
  const submit=vi.fn().mockResolvedValue(true)
  render(<Inventory stock={stock} submit={submit}/>)
  fireEvent.click(button('Transfer'))
  fireEvent.change(screen.getByLabelText('Quantity'),{target:{value:'3'}})
  expect(button('Transfer units').disabled).toBe(true)
  fireEvent.change(screen.getByLabelText('Quantity'),{target:{value:'2'}})
  await userEvent.click(button('Transfer units'))
  expect(submit).toHaveBeenCalledWith({stock:1,destination:2,quantity:2})
})

test('filtering inventory selects the visible warehouse',()=>{
  render(<Inventory stock={stock}/>)
  fireEvent.change(screen.getByLabelText('Warehouse'),{target:{value:'Chennai'}})
  expect(screen.queryByText('Hyderabad',{selector:'td'})).toBeNull()
  expect(screen.getByText('TR-01 / Chennai')).toBeTruthy()
})

test('order controls follow role and order state',()=>{
  const update=vi.fn()
  const order={id:5,status:'HELD',buyer:'buyer',items:[],total:2499,
    events:[],created_at:new Date().toISOString(),expires_at:new Date(Date.now()+60000).toISOString()}
  const view=render(<Orders orders={[order]} staff={false} update={update}/>)
  fireEvent.click(button('Confirm demo order'))
  expect(update).toHaveBeenCalledWith(5,'confirm')
  view.rerender(<Orders orders={[{...order,status:'CONFIRMED'}]} staff update={update}/>)
  expect(screen.queryByText('Confirm demo order')).toBeNull()
  fireEvent.click(button('Mark shipped'))
  expect(update).toHaveBeenCalledWith(5,'ship')
})
