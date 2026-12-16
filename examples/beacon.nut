// A coastal beacon. Coordinates are Z-up.
size(64,64,64);
local palette = [0x1b4859,0x246880,0x4394a0,0x83c9c2,0x445362,0x647580,0x9a9c8a,
                 0x306354,0x519160,0xe9ddba,0xfff3cf,0xb54337,0xe65e41,0x263748,
                 0xffbe53,0xffec86,0x96513b];
foreach(i,c in palette) color(i+1,c);
function island(x,y,r) {
    cylinder(x,y,0,r,3,1);
    select(0,0,0,63,63,2);gradient(Z,1,3);all();
}
island(31,31,30);
for(local i=0;i<8;i++) line(12+i*4,15+i%3,2,14+i*4,15+i%3,2,4);
ellipsoid(32,32,4,21,17,4,5);
ellipsoid(31,32,6,19,16,4,6);
cylinder(32,32,8,15,2,7);
cylinder(32,32,10,14,1,9);
function pine(x,y,h){
 cylinder(x,y,9,1,6,17);
 cone(x,y,12,4,h,8);
 cone(x,y,15,3,h,9);
}
pine(20,33,10);pine(24,41,13);pine(39,41,8);
cylinder(34,30,10,9,2,14);
for(local i=0;i<5;i++) cylinder(34,30,12+i*6,8-i/2,6,i%2==0?11:12);
mode(SUBTRACT);box(32,20,12,36,25,19,1);mode(UNION);
box(32,24,12,36,24,19,17);box(35,23,15,35,23,15,15);
for(local i=0;i<3;i++) {
    local z=20+i*6;
    box(33,22+i,z,35,25,z+3,14);
    box(34,22+i,z+1,34,22+i,z+2,15);
}
cylinder(34,30,42,9,2,14);
cylinder(34,30,44,5,7,15);
select(29,25,45,39,35,49);gradient(Z,15,16);all();
for(local x=30;x<=38;x+=8)for(local y=26;y<=34;y+=8)box(x,y,44,x,y,50,14);
cylinder(34,30,51,7,1,14);
cone(34,30,52,7,7,13);
line(34,30,58,34,30,62,14);
curve(43,46,42,45,46,45,48,46,45,50,46,42,14);
curve(50,46,42,52,46,45,55,46,45,57,46,42,14);
// Pier and foam trails
for(local j=0;j<6;j++) {
    box(31,5+j*2,3,37,6+j*2,3,j%2==0?17:7);
    if(j%2==0) foreach(x in [31,37]) cylinder(x,5+j*2,3,1,3,14);
}
for(local j=0;j<6;j++)box(32,16+j,3,36,16+j,4+j,17);
foreach(p in [[12,24],[15,20],[43,11],[48,14],[50,38],[52,24],[22,10],[29,55]]) {
    line(p[0],p[1],2,p[0]+3,p[1],2,4);
}
