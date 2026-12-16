// Shared GLSL / GLM. One independent random stream per pixel and sample.
uint seed;
float guide;
float uniform01(){
    seed=seed*747796405u+2891336453u;
    uint x=((seed>>((seed>>28u)+4u))^seed)*277803737u;
    return float(((x>>22u)^x)>>8u)*(1.0f/16777216.0f);
}
vec3 hemisphere(vec3 n){
    float angle=6.283185307f*uniform01();
    float r=sqrt(uniform01());
    vec3 t=normalize(cross(n,abs(n.z)<0.9f?vec3(0,0,1):vec3(1,0,0)));
    return t*(r*cos(angle))+cross(n,t)*(r*sin(angle))+n*sqrt(max(0.0f,1.0f-r*r));
}
struct Hit{float t; int id; vec3 n;};
// Amanatides-Woo traversal. In a dielectric, ignore internal faces between like cells.
Hit march(vec3 o,vec3 d,float farT,int medium){
    Hit h;h.t=farT;h.id=0;h.n=vec3(0);
    vec3 inv;
    for(int i=0;i<3;i++)inv[i]=abs(d[i])<1e-8f?1e12f:1.0f/d[i];
    vec3 a=-o*inv,b=(vec3(p.dims)-o)*inv;
    vec3 nearV=min(a,b),farV=max(a,b);
    float first=max(0.0f,max(nearV.x,max(nearV.y,nearV.z)));
    float last=min(farT,min(farV.x,min(farV.y,farV.z)));
    if(last<=first)return h;
    ivec3 cell=clamp(ivec3(floor(o+d*(first+0.0002f))),ivec3(0),ivec3(p.dims)-ivec3(1));
    ivec3 dir=ivec3(sign(inv));
    vec3 next=(vec3(cell)+max(vec3(dir),vec3(0))-o)*inv;
    int axis=nearV.x>=nearV.y&&nearV.x>=nearV.z?0:(nearV.y>=nearV.z?1:2);
    float t=first;
    for(int iter=0;iter<772;iter++){
        bool outside=cell.x<0||cell.y<0||cell.z<0||cell.x>=p.dims.x||cell.y>=p.dims.y||cell.z>=p.dims.z;
        int id=0;
        if(!outside)id=int(grid[cell.x+p.dims.x*(cell.y+cell.z*p.dims.y)]);
        if(id!=medium){
            h.id=medium>0?medium:id;h.t=t;h.n[axis]=-float(dir[axis]);return h;
        }
        if(outside)break;
        axis=next.x<=next.y&&next.x<=next.z?0:(next.y<=next.z?1:2);
        t=next[axis];
        if(t>=farT)break;
        next[axis]+=abs(inv[axis]);cell[axis]+=dir[axis];
    }
    return h;
}
vec3 skyColor(vec3 d){
 vec3 sky=mix(vec3(0.38f,0.47f,0.63f),vec3(0.83f,0.92f,1.0f),clamp(d.z,0.0f,1.0f));
 return mix(sky,vec3(1.0f,0.48f,0.27f),p.atmosphere.y);
}
// Straight shadow-ray approximation through up to four dielectric layers.
vec3 sunlight(vec3 origin,vec3 direction){
 vec3 throughput=vec3(1);
 for(int i=0;i<5;i++){
  Hit entry=march(origin,direction,1000.0f,0);
  if(entry.id==0)return throughput;
  if(data[entry.id*2+1].w>=0.0f)return vec3(0);
  origin+=direction*(entry.t+0.001f);
  Hit exitHit=march(origin,direction,1000.0f,entry.id);
  if(exitHit.id==0)return throughput;
  throughput*=pow(max(vec3(data[entry.id*2]),vec3(0.02f)),vec3(0.18f*exitHit.t))*0.92f;
  origin+=direction*(exitHit.t+0.001f);
 }
 return vec3(0);
}
vec3 directLight(vec3 pos,vec3 n){
    vec3 sun=normalize(vec3(-0.48f,-0.63f,1.0f));
    float ca=cos(p.atmosphere.z),sa=sin(p.atmosphere.z);
    sun=vec3(ca*sun.x-sa*sun.y,sa*sun.x+ca*sun.y,sun.z);
    sun=normalize(sun+hemisphere(sun)*0.12f);
    vec3 light=vec3(0);
    float cosine=dot(sun,n);
    if(cosine>0.0f&&p.toward.w>0.0f)
        light=sunlight(pos,sun)*mix(vec3(1.0f,0.91f,0.80f),vec3(1.0f,0.48f,0.16f),p.atmosphere.y)*(cosine*p.toward.w);
    if(p.pass.w>0){
        int index=512+min(p.pass.w-1,int(uniform01()*float(p.pass.w)));
        vec4 face=data[index];
        int code=int(face.w),axis=(code%6)/2;
        vec3 ln=vec3(0);ln[axis]=code%2==0?1.0f:-1.0f;
        vec3 point=vec3(face);
        point[(axis+1)%3]+=uniform01()-0.5f;
        point[(axis+2)%3]+=uniform01()-0.5f;
        vec3 delta=point-pos;
        float r2=max(0.00001f,dot(delta,delta)),dist=sqrt(r2);
        vec3 wi=delta/dist;
        float weight=max(0.0f,dot(n,wi))*max(0.0f,-dot(ln,wi))*float(p.pass.w)/(3.14159265f*r2);
        if(weight>0.0f&&march(pos,wi,dist-0.002f,0).id==0)
            light+=vec3(data[(code/6)*2+1])*min(weight,4.0f);
    }
    return light;
}
vec3 samplePixel(int x,int y,int s){
    seed=(uint(x)+uint(y)*uint(p.dims.w))^((uint(s)+1u)*2654435769u);
    float fx=(float(x)+uniform01())/float(p.dims.w)-0.5f;
    float fy=0.5f-(float(y)+uniform01())/float(p.dims.w);
    vec3 d=vec3(p.toward);
    vec3 o=vec3(p.center)+(vec3(p.right)*fx+vec3(p.up)*fy)*p.center.w-d*500.0f;
    vec3 energy=vec3(1),result=vec3(0);
    int medium=0;
    bool specular=true;
    vec3 boundary=vec3(0);
    for(int depth=0;depth<p.pass.z;depth++){
        Hit h=march(o,d,1100.0f,medium);
        // Infinite studio floor for elevated views. Axial views keep a clean background.
        if(p.atmosphere.w==0.0f&&h.id==0&&depth==0&&d.z< -0.1f&&d.z> -0.99f){
            h.t=-o.z/d.z;h.n=vec3(0,0,1);h.id=-1;
        }
        if(depth==0 && (s==0||p.atmosphere.w>0.0f))guide=float(h.id*8)+dot(h.n,vec3(1,2,3));
        if(h.id==0){
            if(depth==0&&p.atmosphere.w>0.0f)return vec3(0);
            result+=energy*skyColor(d)*p.right.w;break;
        }
        if(p.atmosphere.x>0.0f&&medium==0){
            float distanceToHit=depth==0?max(0.0f,h.t-500.0f+p.center.w*0.5f):h.t;
            float tr=exp(-distanceToHit*p.atmosphere.x);
            result+=energy*(1.0f-tr)*skyColor(d)*p.right.w;
            energy*=tr;
        }
        vec3 hit=o+h.t*d;
        vec3 n=h.t==0.0f&&dot(boundary,boundary)>0.5f?boundary:h.n;
        boundary=vec3(0);
        o=hit+0.001f*n;
        int k=max(0,h.id)*2;
        vec4 base=data[k],mat=data[k+1];
        if(medium>0)energy*=pow(max(vec3(base),vec3(0.02f)),vec3(0.18f*h.t));
        if(specular)result+=energy*vec3(mat);
        if(mat.w<0.0f){
            float ior=-mat.w;
            float eta=medium>0?ior:1.0f/ior;
            vec3 transmitted=refract(d,n,eta);
            float f0=(ior-1.0f)/(ior+1.0f);f0*=f0;
            float fresnel=f0+(1.0f-f0)*pow(clamp(1.0f+dot(d,n),0.0f,1.0f),5.0f);
            if(dot(transmitted,transmitted)<0.1f||uniform01()<fresnel)d=reflect(d,n);
            else{
                vec3 perturbed=normalize(mix(transmitted,hemisphere(-n),base.w*base.w));
                boundary=n;d=perturbed;o=hit-0.001f*n;medium=medium==0?h.id:0;
            }
            specular=true;continue;
        }
        float rough=base.w;
        if(mat.w>0.0f&&uniform01()<mat.w){
            vec3 reflected=reflect(d,n);
            d=normalize(mix(reflected,hemisphere(n),rough*rough));
            float edge=pow(clamp(1.0f-dot(n,reflected),0.0f,1.0f),5.0f);
            energy*=mix(vec3(base),vec3(1),edge);specular=true;continue;
        }
        vec3 albedo=vec3(base);
        result+=energy*albedo*directLight(o,n);
        vec3 bounce=hemisphere(n);
        if(p.up.w>0.0f||depth==p.pass.z-1){
            Hit ao=march(o,bounce,p.up.w>0.0f?p.up.w:1000.0f,0);
            float ambient=ao.id==0?1.0f:0.14f;
            result+=energy*albedo*mix(vec3(0.68f,0.79f,1.0f),vec3(1.0f,0.56f,0.35f),p.atmosphere.y)*(ambient*p.right.w);
            break;
        }
        energy*=albedo;d=bounce;specular=false;
    }
    return min(result,vec3(50.0f));
}
