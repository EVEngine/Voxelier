// Lunar moth. Markings are mirrored inside the full canvas.
size(47,9,35);
vx.palette();
color(21,0x12283b);
color(22,0x245674);
color(23,0x188688);
color(24,0x62c6a2);
color(25,0xd5e995);
color(26,0xf8b45b);
symmetry(1);
for(local i=0;i<19;i++){
    local x=3+i;
    local top=32-(i*i)/29;
    local bottom=25-(i*2)/3;
    box(x,3,bottom,x,5,top,21);
    if(i>0) box(x,2,bottom+1,x,5,top-1,i<4?23:24);
}
ellipsoid(14,4,12,7,2,8,21);
ellipsoid(14,3,12,6,2,7,23);
stroke(9,4,9,6,4,2,1,21);
line(9,3,9,6,3,2,26);
box(6,4,0,6,4,1,26);
stroke(22,3,18,12,3,9,1,24);
line(4,2,29,21,2,19,22);
line(8,2,31,21,2,20,22);
ellipsoid(11,2,25,4,1,4,21);
ellipsoid(11,1,25,3,1,3,26);
box(10,0,24,12,0,26,21);
box(10,0,26,10,0,26,16);
ellipsoid(14,2,11,3,1,3,21);
ellipsoid(14,1,11,2,1,2,25);
box(14,0,11,14,0,11,26);
stroke(22,4,24,19,4,30,1,21);
box(18,3,30,19,4,31,26);
symmetry(0);
ellipsoid(23,4,16,2,3,11,21);
ellipsoid(23,4,24,3,3,3,22);
box(22,1,24,24,2,25,26);
for(local i=8;i<21;i+=3) box(22,1,i,24,3,i,25);
