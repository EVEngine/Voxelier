// Run from the workspace root after generating the six JoVox grids.
import fs from 'node:fs';
import zlib from 'node:zlib';
import path from 'node:path';
const [raw, refs, out] = process.argv.slice(2);
if (!raw || !refs || !out) throw Error('Usage: node assemble.mjs RAW_VOX_DIR REFERENCE_PNG_DIR OUTPUT_DIR');
fs.mkdirSync(path.join(out,'parts'),{recursive:true});
const names=['hull','bench','oar-A','oar-B','oarlock-A','oarlock-B'];
const sum=a=>a.reduce((s,v)=>s+v,0), dot=(a,b)=>sum(a.map((v,i)=>v*b[i])), cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]], unit=a=>a.map(x=>x/Math.hypot(...a));
const u32=n=>{let b=Buffer.alloc(4);b.writeUInt32LE(n);return b;};
function chunk(id,b,k=Buffer.alloc(0)){return Buffer.concat([Buffer.from(id),u32(b.length),u32(k.length),b,k]);}
function readGrid(file){
 const b=fs.readFileSync(file);let i=b.indexOf('XYZI',20);if(i<0)throw Error(file);
 return Array.from({length:b.readUInt32LE(i+12)},(_,k)=>[...b.subarray(i+16+4*k,i+19+4*k)]);
}
const palette=Buffer.alloc(1024);
function writeGrid(file,size,points){
 const body=Buffer.concat([chunk('SIZE',Buffer.concat(size.map(u32))),chunk('XYZI',Buffer.concat([u32(points.length),Buffer.from(points.flat())])),chunk('RGBA',palette)]);
 fs.writeFileSync(file,Buffer.concat([Buffer.from('VOX '),u32(150),chunk('MAIN',Buffer.alloc(0),body)]));
}
function swatches(name){
 const data=fs.readFileSync(path.join(refs,name+'.png')), zs=[];let w=data.readUInt32BE(16),h=data.readUInt32BE(20);
 if(data[25]!==6||data[24]!==8)throw Error('Expected RGBA8 PNG');
 for(let i=8;i<data.length;){let n=data.readUInt32BE(i);if(data.toString('ascii',i+4,i+8)==='IDAT')zs.push(data.subarray(i+8,i+8+n));i+=n+12;}
 const buf=zlib.inflateSync(Buffer.concat(zs)), stride=w*4, pixels=[],prev=Buffer.alloc(stride),row=Buffer.alloc(stride);
 for(let y=0;y<h;y++){
 const start=y*(1+stride), filter=buf[start];
 for(let x=0;x<stride;x++){let a=x>=4?row[x-4]:0,b=prev[x],c=x>=4?prev[x-4]:0,p=a+b-c,pa=Math.abs(p-a),pb=Math.abs(p-b),pc=Math.abs(p-c);
 row[x]=buf[start+1+x]+[0,a,b,(a+b)>>1,pa<=pb&&pa<=pc?a:pb<=pc?b:c][filter];}
 for(let x=0;x<stride;x+=8)if(row[x+3]>220)pixels.push([...row.subarray(x,x+3)]);
 row.copy(prev);}
 pixels.sort((a,b)=>dot(a,[.21,.72,.07])-dot(b,[.21,.72,.07]));
 return [.09,.27,.48,.68,.87].map(q=>pixels[Math.floor(q*pixels.length)]);
}
const smallest=a=>a.reduce((v,x)=>Math.min(v,x),Infinity), largest=a=>a.reduce((v,x)=>Math.max(v,x),-Infinity);
function axes(points,name){
 const mean=[0,1,2].map(i=>sum(points.map(p=>p[i]))/points.length);
 const cov=(i,j)=>sum(points.map(p=>(p[i]-mean[i])*(p[j]-mean[j])));
 let angle=.5*Math.atan2(2*cov(0,1),cov(0,0)-cov(1,1));
 let a=[Math.cos(angle),Math.sin(angle),0],z=[0,0,1];
 if(name.startsWith('oar-')){
 const m=[0,1,2].map(i=>[0,1,2].map(j=>cov(i,j)));
 for(let k=0;k<16;k++)a=unit(m.map(row=>dot(row,a)));
 }
 let b=unit(cross(z,a)); z=unit(cross(a,b));
 if(name.startsWith('oarlock')){
 // Estimate the ring plane from the two leading covariance directions.
 const m=[0,1,2].map(i=>[0,1,2].map(j=>cov(i,j)));
 const mul=v=>m.map(row=>dot(row,v));
 let first=unit([1,.51,.37]);for(let i=0;i<32;i++)first=unit(mul(first));
 let second=unit(cross(first,Math.abs(first[2])<.9?[0,0,1]:[1,0,0]));
 for(let i=0;i<32;i++){const v=mul(second),k=dot(first,v);second=unit(v.map((x,j)=>x-k*first[j]));}
 a=unit(cross(first,second));const up=Math.abs(a[2])<.85?[0,0,1]:first;
 b=unit(cross(up,a));z=unit(cross(a,b));return [a,b,z];
 }
 const d=points.map(p=>dot(p,a)),lo=smallest(d),hi=largest(d);
 const endWidth=end=>{let vals=points.filter((p,i)=>end?d[i]>hi-(hi-lo)*.22:d[i]<lo+(hi-lo)*.22).map(p=>dot(p,b));return largest(vals)-smallest(vals);};
 if((name==='hull'||name.startsWith('oar-'))&&endWidth(true)<endWidth(false)){a=a.map(v=>-v);b=b.map(v=>-v);}
 // Hull positive longitudinal direction points to its broader stern.
 return [a,b,z];
}
const doc={asset:{version:'2.0',generator:'Voxelier six-part assembly'},scene:0,scenes:[{nodes:[0]}],nodes:[{name:'Boat (Z-up to glTF Y-up)',rotation:[-Math.SQRT1_2,0,0,Math.SQRT1_2],children:[]}],meshes:[],buffers:[{}],bufferViews:[],accessors:[]},binary=[];
let byteLength=0;
function accessor(arr,type,component,n,bounds){
 const b=Buffer.from(arr.buffer,arr.byteOffset,arr.byteLength), pad=(4-b.length%4)%4;
 let view=doc.bufferViews.push({buffer:0,byteOffset:byteLength,byteLength:b.length})-1;binary.push(b,Buffer.alloc(pad));byteLength+=b.length+pad;
 return doc.accessors.push({bufferView:view,componentType:component,type,count:arr.length/n,...bounds})-1;
}
const rad=v=>v*Math.PI/180;
const q=(v,axis)=>[...axis.map(k=>k*Math.sin(v/2)),Math.cos(v/2)];
const poses=new Map(),world=new Map(), key=p=>p.join(',');
const config={
 hull:{dims:[64,29,17],origin:[29,31,33],yaw:90},
 bench:{dims:[24,5,8],origin:[29,34,33],yaw:0},
 'oarlock-A':{dims:[2.8,5,6],origin:[42,32,37.7],yaw:-26},
 'oarlock-B':{dims:[2.8,5,6],origin:[16,35,37.7],yaw:209},
 'oar-A':{dims:[28.5,4.8,2.4],yaw:-26,pitch:22},
 'oar-B':{dims:[24,4.8,2.4],yaw:209,pitch:24}
};
for(const name of ['hull','bench','oarlock-A','oarlock-B','oar-A','oar-B']){
 const id=names.indexOf(name),source=readGrid(path.join(raw,name+'.vox')),basis=axes(source,name),c=config[name],oar=name.startsWith('oar-'),lock=name.startsWith('oarlock'),side=name.slice(-1);
 const colors=swatches(name);colors.forEach((col,i)=>palette.set([...col,255],4*(id*5+i)));
 const projected=source.map(p=>basis.map(v=>dot(v,p))),lo=[0,1,2].map(i=>smallest(projected.map(p=>p[i]))-.5),hi=[0,1,2].map(i=>largest(projected.map(p=>p[i]))+.5);
 const uv=p=>basis.map((v,i)=>(dot(v,p)-lo[i])/(hi[i]-lo[i]));
 const anchor=[.5,.5,lock?.12:.5];
 if(oar){
 const grip=source.map(uv).filter(p=>Math.abs(p[0]-.09)<.035);
 if(!grip.length)throw Error(name+' missing grip');
 anchor[0]=.09;
 for(const i of [1,2])anchor[i]=sum(grip.map(p=>p[i]))/grip.length;
 }
 const local=p=>uv(p).map((v,i)=>(v-anchor[i])*c.dims[i]);
 const parent=poses.get('oarlock-'+side), parentYaw=oar?parent.yaw:0;
 const yaw=rad(c.yaw),pitch=rad(c.pitch||0),origin=oar?parent.origin.map((v,i)=>v+(i===2?2.28:0)):c.origin;
 const pose=v=>{let x=v[0]*Math.cos(pitch)+v[2]*Math.sin(pitch),z=-v[0]*Math.sin(pitch)+v[2]*Math.cos(pitch);return [origin[0]+x*Math.cos(yaw)-v[1]*Math.sin(yaw),origin[1]+x*Math.sin(yaw)+v[1]*Math.cos(yaw),origin[2]+z];};
 const occupied=new Set(source.map(key)), colored=[],pos=[],norm=[],rgb=[],inds=[];
 const node=(n,p)=>{let index=doc.nodes.push(n)-1;(doc.nodes[p].children??=[]).push(index);return index;};
 let parentIndex=oar?parent.index:name==='hull'?0:poses.get('hull').index;
 let translation=oar?[0,0,2.28]:name==='hull'?origin:origin.map((v,i)=>v-config.hull.origin[i]);
 // Hull geometry yaw belongs to mesh only, children use world-aligned axes.
 let index=node({name:name+(lock?' yaw pivot':oar?' shaft heading':' origin'),translation,rotation:name==='hull'?[0,0,0,1]:q(yaw-parentYaw,[0,0,1]),...(lock?{extras:{rotationAxis:[0,0,1]}}:{})},parentIndex);
 poses.set(name,{origin,yaw,index});
 let meshIndex=name==='hull'?node({name:'Hull geometry',rotation:q(yaw,[0,0,1])},index):oar?node({name:name+' pitch pivot',rotation:q(pitch,[0,1,0]),extras:{rotationAxis:[0,1,0]}},index):index;
 const roof=new Map(), section=new Map();
 if(name==='hull')for(const p of source){
 const column=p[0]+64*p[1],slice=Math.floor(uv(p)[0]*24);
 roof.set(column,Math.max(roof.get(column)??-1,p[2]));section.set(slice,Math.max(section.get(slice)??-1,p[2]));
 }
 for(const p of source){
 const [u,v,w]=uv(p), band=Math.floor(w*11)%3, stripe=Math.floor(v*9)%3;
 const cap=name==='hull'&&roof.get(p[0]+64*p[1])-p[2]<=1;
 const rim=cap&&section.get(Math.floor(u*24))-p[2]<=5;
 const shade=name==='hull'?(rim?4:cap?1+Math.floor(v*8)%2:w<.2?0:1+band%2):name==='bench'?(w>.78?2+stripe:1):oar?(u>.62?2+stripe:u<.12?3:1+Math.floor(u*12)%2):Math.min(4,Math.floor(w*5));
 const col=id*5+shade+1;colored.push([...p,col]);
 for(let axis=0;axis<3;axis++)for(const sign of [-1,1]){
 const n=[...p];n[axis]+=sign;if(occupied.has(key(n)))continue;
 const corners=[];for(const [e,f] of [[-1,-1],[1,-1],[1,1],[-1,1]]){const pt=[...p];pt[axis]+=.5*sign;pt[(axis+1)%3]+=.5*e;pt[(axis+2)%3]+=.5*f;corners.push(local(pt));}
 if(sign<0)corners.reverse();const sub=(a,b)=>a.map((v,i)=>v-b[i]),normal=unit(cross(sub(corners[1],corners[0]),sub(corners[2],corners[0]))),start=pos.length/3;
 for(const corner of corners){pos.push(...corner);norm.push(...normal);rgb.push(...colors[shade],255);}
 inds.push(start,start+1,start+2,start,start+2,start+3);
 }
 // Forward-sample subcells to preserve thin skins under anisotropic resizing.
 for(const dx of [-.34,0,.34])for(const dy of [-.34,0,.34])for(const dz of [-.34,0,.34]){
 const cell=pose(local([p[0]+dx,p[1]+dy,p[2]+dz])).map(v=>Math.round(v*2));world.set(key(cell),[...cell,col]);}
 }
 writeGrid(path.join(out,'parts',name+'.vox'),[64,64,64],colored);
 const mins=[Infinity,Infinity,Infinity],maxs=mins.map(()=>-Infinity);pos.forEach((v,i)=>{mins[i%3]=Math.min(mins[i%3],v);maxs[i%3]=Math.max(maxs[i%3],v);});
 const attributes={POSITION:accessor(new Float32Array(pos),'VEC3',5126,3,{min:mins,max:maxs}),NORMAL:accessor(new Float32Array(norm),'VEC3',5126,3),COLOR_0:accessor(new Uint8Array(rgb),'VEC4',5121,4,{normalized:true})};
 doc.nodes[meshIndex].mesh=doc.meshes.push({name,primitives:[{attributes,indices:accessor(new Uint32Array(inds),'SCALAR',5125,1)}]})-1;
 console.log(name,source.length,'cells',JSON.stringify({origin,yaw:c.yaw,pitch:c.pitch||0}));
}
const combined=[...world.values()],min=[0,1,2].map(i=>smallest(combined.map(p=>p[i]))),size=min.map((v,i)=>1+largest(combined.map(p=>p[i]))-v);
if(size.some(v=>v>256))throw Error('VOX grid overflow');
writeGrid(path.join(out,'boat.vox'),size,combined.map(p=>[...min.map((v,i)=>p[i]-v),p[3]]));
// Each inspection clip exercises one hinge about its own bind origin.
const times=accessor(new Float32Array([0,.5,1,1.5,2]),'SCALAR',5126,1,{min:[0],max:[2]});
doc.animations=[];
for(const [idx,n] of doc.nodes.entries()){
 const axis=n.extras?.rotationAxis;if(!axis)continue;
 const base=2*Math.atan2(dot(n.rotation.slice(0,3),axis),n.rotation[3]);
 const rotations=[0,15,0,-15,0].flatMap(delta=>q(base+rad(delta),axis));
 const output=accessor(new Float32Array(rotations),'VEC4',5126,4);
 doc.animations.push({name:n.name,samplers:[{input:times,output,interpolation:'LINEAR'}],channels:[{sampler:0,target:{node:idx,path:'rotation'}}]});
}
doc.buffers[0].byteLength=byteLength;const json=Buffer.from(JSON.stringify(doc)),jsonPad=Buffer.alloc((4-json.length%4)%4,32);
const chunks=Buffer.concat([u32(json.length+jsonPad.length),Buffer.from('JSON'),json,jsonPad,u32(byteLength),Buffer.from('BIN\0'),...binary]);
fs.writeFileSync(path.join(out,'boat.glb'),Buffer.concat([Buffer.from('glTF'),u32(2),u32(chunks.length+12),chunks]));
