// Only the two immutable, reviewed official assets are eligible. All other
// plugin resources (including generated narrator content) pass through.
module.exports=async function localizedSwarm(response,url,patches){
  if(response.status!==200 || url.protocol!=='plugin:' || !['/','/index.html','/app.js'].includes(url.pathname))return response;
  const length=response.headers.get('content-length');
  if(length && !patches.some(p=>Math.abs(Number(length)-p.bytes)<=2))return response;
  const reader=response.clone().body?.getReader();
  if(!reader)return response;
  try{
    let size=0;const parts=[];
    while(true){
      const {value,done}=await reader.read();if(done)break;
      size+=value.length;if(size>200000){void reader.cancel().catch(()=>{});return response}
      parts.push(Buffer.from(value));
    }
    const original=Buffer.concat(parts),text=original.toString('utf8').trimEnd();
    const hash=require('node:crypto').createHash('sha256').update(text).digest('hex');
    const patch=patches.find(p=>p.hash===hash);
    if(!patch)return response;
    let body=text;
    for(const [a,b,value] of patch.edits)body=body.slice(0,a)+value+body.slice(b);
    const headers=new Headers(response.headers);
    for(const key of ['content-length','content-encoding','etag','content-md5'])headers.delete(key);
    return new Response(body,{headers,status:response.status,statusText:response.statusText});
  }catch{return response}
};
