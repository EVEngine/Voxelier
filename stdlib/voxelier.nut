::vx <- {};
vx.palette <- function() {
    local colors = [0x403342,0x87503d,0xd49257,0xffe4b2,0xb63639,0xec6240,0xffbe58,
                    0x214853,0x227868,0x61ab67,0xabcc64,0x596079,0xa5a5aa,0x388eab,
                    0xff8390,0xfff5dd,0x573b33,0xe5be86,0x18637a,0x87d8cd];
    foreach(i,c in colors) ::color(i+1,c);
    ::emit(7,45,1);
}
vx.house <- function(x,y,z,w=10,d=14,h=10) {
    // Ridge parallel to Y. w is the half width including eaves.
    local a=x+2,b=x+w*2-2,c=y+2,e=y+d-2,m=x+w;
    ::box(a,c,z,b,e,z+h,4);
    ::box(a,c,z,b,e,z+1,12);
    foreach(i in [a,b,m-2,m+2]) ::box(i,c,z,i,e,z+h,2);
    foreach(j in [c,e]) {
        ::box(a,j,z+2,b,j,z+h-1,4);
        foreach(i in [a,b,m-2,m+2]) ::box(i,j,z,i,j,z+h,2);
        foreach(i in [a+1,b-3]) {
            ::box(i,j,z+4,i+2,j,z+7,7);
            ::box(i+1,j,z+4,i+1,j,z+7,2);
            ::box(i,j,z+6,i+2,j,z+6,2);
            ::box(i-1,j-1,z+3,i+3,j,z+3,3);
        }
    }
    foreach(j in [c+2,e-4]) {
        ::box(b,j,z+4,b,j+2,z+7,7);
        ::box(b,j+1,z+4,b,j+1,z+7,2);
        ::box(b,j,z+6,b,j+2,z+6,2);
        ::box(b,j-1,z+3,b+1,j+3,z+3,3);
    }
    ::box(m-1,c,z,m+1,c,z+6,8);
    ::box(m+1,c-1,z+3,m+1,c-1,z+3,7);
    ::box(m-2,y,z,m+2,c-1,z,13);
    ::box(a,c,z+h-1,b,e,z+h,2);
    for(local i=0;i<=w;i++) {
        if(i>=2) ::box(x+i,c,z+h+i-2,x+2*w-i,e,z+h+i,4);
        foreach(j in [x+i,x+2*w-i]) {
            ::box(j,y,z+h+i-1,j,y+d,z+h+i,5);
            for(local t=0;t<=d;t++) if((t+i*3)%5!=0)
                ::box(j,y+t,z+h+i,j,y+t,z+h+i,6);
            ::box(j,y,z+h+i-1,j,y,z+h+i,2);
        }
    }
    ::box(m,y,z+h+w,m,y+d,z+h+w,3);
    ::box(m+3,e-4,z+h,m+5,e-2,z+h+w+1,12);
    ::box(m+2,e-5,z+h+w+2,m+6,e-1,z+h+w+2,13);
    ::box(m+3,e-4,z+h+w+3,m+5,e-2,z+h+w+3,1);
}
vx.pine <- function(x,y,z,r=5) {
    ::box(x+r,y+r,z,x+r,y+r,z+r*3,17);
    for(local i=0;i<3;i++)
        ::cone(x+r,y+r,z+2+i*r,r-i,2*r,8+i);
}
vx.tree <- function(x,y,z,r=5) {
    ::box(x+r-1,y+r-1,z,x+r,y+r,z+2*r,2);
    ::sphere(x+r,y+r,z+2*r,r,9);
    ::sphere(x+r-1,y+r,z+2*r+2,r-1,10);
    ::sphere(x+r+1,y+r-1,z+2*r+3,r-2,11);
}
vx.bench <- function(x,y,z,w=9) {
    foreach(i in [x+1,x+w-2]) {
        ::box(i,y,z,i,y+2,z+2,1);
        ::box(i,y+2,z,i,y+2,z+6,1);
    }
    ::box(x,y,z+2,x+w-1,y+2,z+2,3);
    ::box(x,y+2,z+4,x+w-1,y+2,z+5,3);
}
vx.table <- function(x,y,z,w=8) {
    foreach(i in [x+1,x+w-2]) foreach(j in [y+1,y+4]) ::box(i,j,z,i,j,z+3,2);
    ::box(x,y,z+4,x+w-1,y+5,z+4,3);
}
vx.lamp <- function(x,y,z,h=8) {
    ::box(x,y,z,x+2,y+2,z+1,12);
    ::box(x+1,y+1,z,x+1,y+1,z+h,1);
    ::box(x,y,z+h,x+2,y+2,z+h+3,7);
    foreach(i in [x,x+2]) foreach(j in [y,y+2]) ::box(i,j,z+h,i,j,z+h+3,1);
    foreach(k in [z+h-1,z+h+4]) ::box(x,y,k,x+2,y+2,k,8);
    ::box(x+1,y+1,z+h+5,x+1,y+1,z+h+5,3);
}
vx.planter <- function(x,y,z,w=6,seed=0) {
    ::box(x,y,z,x+w-1,y+2,z+1,2);
    ::box(x,y,z+2,x+w-1,y+2,z+2,10);
    for(local i=0;i<w;i+=2) {
        seed=(seed*25173+13849)%65536;
        local j=y+seed%3;
        ::box(x+i,j,z+3,x+i,j,z+3,seed>32767?15:16);
    }
}
vx.tower <- function(x,y,z,h=16) {
    ::cylinder(x+7,y+7,z,5,h,13);
    for(local k=2;k<h;k+=5) ::cylinder(x+7,y+7,z+k,5,1,12);
    ::box(x+6,y+2,z,x+8,y+3,z+4,2);
    ::box(x+7,y+2,z+h-4,x+7,y+2,z+h-2,7);
    ::box(x+12,y+7,z+h-4,x+12,y+7,z+h-2,7);
    ::cylinder(x+7,y+7,z+h,6,1,2);
    ::cone(x+7,y+7,z+h+1,7,10,19);
    ::box(x+7,y+7,z+h+10,x+7,y+7,z+h+12,3);
    ::box(x+8,y+7,z+h+11,x+11,y+7,z+h+12,5);
}
vx.rock <- function(x,y,z,r=5) {
    ::ellipsoid(x+r,y+r,z+r-1,r,r-1,r-1,12);
    ::ellipsoid(x+r+1,y+r,z+r,r-2,r-2,r,13);
}
vx.crystal <- function(x,y,z,h=9) {
    ::cylinder(x+2,y+2,z,2,h-3,14);
    ::cone(x+2,y+2,z+h-3,2,4,20);
    ::box(x+2,y,z+1,x+2,y,z+h-4,7);
}
vx.cart <- function(x,y,z,w=8) {
    foreach(i in [x+1,x+w-2]) foreach(j in [y,y+6]){
        ::box(i-1,j,z,i+1,j,z+2,1);
        ::box(i,j,z+1,i,j,z+1,13);
    }
    ::box(x,y+1,z+2,x+w-1,y+5,z+3,2);
    ::box(x,y,z+3,x+w-1,y+6,z+3,3);
    ::box(x,y+1,z+4,x+w-1,y+1,z+5,3);
    ::box(x,y+5,z+4,x+w-1,y+5,z+5,3);
    ::box(x+1,y+2,z+4,x+w-2,y+4,z+5,18);
}
vx.ranger <- function(x,y,z,stride=0) {
    foreach(i in [2,5]){
        local j=3+(i==2?stride:-stride);
        ::box(x+i,y+j,z,x+i+1,y+j+1,z+1,1);
        ::box(x+i,y+j,z+1,x+i,y+j,z+3,8);
        ::box(x+i,y+(j<3?j:3),z+3,x+i,y+(j>3?j:3),z+3,8);
    }
    ::box(x+2,y+2,z+4,x+6,y+5,z+8,9);
    ::box(x+2,y+2,z+5,x+6,y+5,z+5,2);
    ::box(x+4,y+1,z+5,x+4,y+1,z+5,3);
    foreach(i in [1,7]){
        ::box(x+i,y+2,z+6,x+i,y+4,z+8,8);
        local swing=3+(i==1?-stride:stride);
        ::box(x+i,y+(swing<3?swing:3),z+6,x+i,y+(swing>3?swing:3),z+6,8);
        ::box(x+i,y+swing,z+5,x+i,y+swing+1,z+5,18);
    }
    ::box(x+1,y+1,z+9,x+7,y+5,z+9,6);
    ::box(x+2,y+1,z+10,x+6,y+5,z+13,18);
    foreach(i in [3,5]) ::box(x+i,y,z+11,x+i,y,z+11,1);
    ::box(x,y,z+13,x+8,y+6,z+13,2);
    ::box(x+2,y+1,z+14,x+6,y+5,z+15,3);
    ::box(x+2,y+1,z+14,x+6,y+1,z+14,5);
}
vx.island <- function(x,y,z,w=40,h=12,seed=42) {
    ::select(x,y,z,x+w-1,y+w-1,z+h-1);
    ::terrain(8,11,w/2,seed,h);
    ::all();
}
