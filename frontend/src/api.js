export const money = n => new Intl.NumberFormat('en-IN', {
  style:'currency', currency:'INR', maximumFractionDigits:0,
}).format(n)
export const orderNo = n => 'AS-' + String(n).padStart(5,'0')
export const time = date => new Date(date).toLocaleString('en-IN', {
  day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit',
})
export const pretty = status => status[0]+status.slice(1).toLowerCase().replaceAll('_',' ')

export async function api(path, {body, csrf, key, signal}={}) {
  const response = await fetch('/api/'+path, {
    method:body ? 'POST' : 'GET', credentials:'same-origin', signal,
    headers:{
      ...(body && {'Content-Type':'application/json','X-CSRFToken':csrf}),
      ...(key && {'Idempotency-Key':key}),
    },
    body:body ? JSON.stringify(body) : undefined,
  })
  const result = await response.json().catch(()=>null)
  if(!response.ok || !result) {
    const err = new Error(result?.error || 'Request failed. Refresh and try again.')
    err.status = response.status
    throw err
  }
  return result
}
