#version 450
layout(location=0) in uvec4 data;
layout(push_constant) uniform Camera {mat4 vp;} camera;
layout(location=0) out vec3 color;
layout(location=1) out vec3 world;
void main(){
    vec3 p=vec3(data.x&65535u,data.x>>16,data.y&65535u);
    uint face=data.z>>24;
    vec2 corners[4]=vec2[](vec2(0),vec2(1,0),vec2(1),vec2(0,1));
    int ids[6]=int[](0,1,2,0,2,3);
    int id=ids[gl_VertexIndex];
    vec2 st=corners[id];
    if(face==1||face==3||face==5)st.x=1-st.x;
    vec2 uv=st*vec2((data.y>>16)&255u,data.y>>24);
    p+=face<2?vec3(0,uv.y,uv.x):face<4?vec3(uv.x,0,uv.y):vec3(uv,0);
    world=p;
    gl_Position=camera.vp*vec4(p,1);
    float lights[6]=float[](.64,.87,.70,.90,1.05,.52);
    float ao=float((data.w>>(2*id))&3u);
    color=unpackUnorm4x8(data.z).rgb*lights[face]*(.71+.097*ao);
}
