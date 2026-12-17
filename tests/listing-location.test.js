const {test}=require('node:test'),assert=require('node:assert/strict'),{execFileSync}=require('node:child_process');
const scripts=JSON.parse(execFileSync('python3',['-c','import json,ebay_search_test as e,kijiji_search_test as k; print(json.dumps([e.DETAILS,k.DETAILS]))'],{encoding:'utf8'}));
test('extracts marketplace listing locations when provided and leaves missing locations empty',()=>{
 const title={innerText:'Laptop'},price={innerText:'$100'},description={innerText:'Description'};
 const loc={children:[],textContent:'Located in:',innerText:'Located in:',parentElement:{innerText:'Located in:\nOttawa, Ontario, Canada',parentElement:null}};
 const ebay=new Function('document','location','url',`return (function(){${scripts[0]}})(url)`);const runEbay=present=>ebay.call(null,{querySelector:s=>s.startsWith('h1')?title:s.includes('x-price-primary')?price:null,querySelectorAll:()=>present?[loc]:[]},{pathname:'/itm/1'},'https://www.ebay.ca/itm/1');
 assert.equal(runEbay(true).listing_location,'Ottawa, Ontario, Canada');assert.equal(runEbay(false).listing_location,null);
 const kijiji=new Function('document','location','url',`return (function(){${scripts[1]}})(url)`);const runKijiji=present=>kijiji.call(null,{querySelector:s=>s==='h1'?title:s.includes('vip-price')?price:s.includes('vip-description')?description:s.includes('vip-location')&&present?{innerText:'Toronto, ON'}:null,querySelectorAll:()=>[]},{pathname:'/item/1'},'https://www.kijiji.ca/item/1');
 assert.equal(runKijiji(true).listing_location,'Toronto, ON');assert.equal(runKijiji(false).listing_location,null);
});
