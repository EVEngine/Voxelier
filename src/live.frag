#version 450
layout(location=0) in vec3 color;
layout(location=1) in vec3 world;
layout(location=0) out vec4 outColor;
layout(push_constant) uniform Overlay {
    layout(offset=64) vec4 bounds[4];
} edit;

vec3 mark(vec3 base,int i,vec3 tint) {
    vec3 a=edit.bounds[i].xyz, b=edit.bounds[i+1].xyz;
    if(edit.bounds[i].w==0 || any(lessThan(world,a-.02)) || any(greaterThan(world,b+.02)))
        return base;
    vec3 d=min(world-a,b-world);
    float edge=min(max(d.x,d.y),min(max(d.y,d.z),max(d.z,d.x)));
    return mix(base,tint,edge<.28 ? .96 : .38);
}
void main(){
    vec3 c=mark(color,2,vec3(1,.38,.08));
    outColor=vec4(mark(c,0,vec3(.05,1,.82)),1);
}
