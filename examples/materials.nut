// Three identical spheres on a tiled stage: ceramic, brushed gold and blue glass.
size(88,48,36);
color(1,0x394058);
color(2,0x9299af);
color(3,0xf7ddbb);
color(4,0xe07354);
color(5,0xf5bd62);
color(6,0x99edff);
color(7,0xffb368);
color(8,0x78ceff);
metal(5,22);
glass(6,4);
emit(7,85,2);
emit(8,70,2);
box(1,3,0,86,45,1,1);
for(local x=0;x<14;x++)for(local y=0;y<7;y++)
    box(2+6*x,4+6*y,2,7+6*x,9+6*y,2,((x+y)%2==0)?2:3);
for(local i=0;i<3;i++){
    local x=17+i*27;
    cylinder(x,22,3,12,2,1);
    cylinder(x,22,5,11,1,3);
    sphere(x,22,16,10,4+i);
}
for(local i=0;i<4;i++){
    local x=4+i*26;
    box(x,37,3,x+1,38,32,1);
    box(x,36,5,x+1,36,30,(i%2==0)?7:8);
}
