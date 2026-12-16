size(80,72,58);
vx.palette();
ramp(21,28,0x214c4c,0xb6cf6e);
ramp(30,35,0x35384c,0x9793a2);
ramp(36,40,0x69382b,0xc68850);
color(41,0x4bbce0);
dielectric(41,6,133);
metal(3,34);
// Layered cliffs and a shallow lagoon.
box(0,0,0,79,71,1,14);
select(0,0,1,79,71,1);
ramp(42,46,0x09728b,0x7ee5cf);
texture(42,46,6,301);
all();
box(0,0,2,79,71,3,41);
select(2,23,0,77,70,16);
terrain(30,35,17,83,16);
all();
box(8,25,2,70,64,12,32);
select(5,24,1,72,66,12);
texture(30,35,6,51);
all();
box(7,24,13,71,65,13,24);
select(7,24,13,71,65,13);
texture(21,28,9,112);
all();
box(16,34,14,60,43,14,18);
box(34,24,14,43,43,14,18);
// Stairway and landing.
for(local i=0;i<10;i++) {
    box(34,4+i*2,4,43,5+i*2,4+i,2);
    box(34,4+i*2,4+i,43,5+i*2,4+i,3);
}
foreach(i in [34,43]) {
    stroke(i,4,6,i,24,16,1,17);
    foreach(j in [4,12,20]) box(i,j,4,i,j,7+(j-4)/2,2);
}
vx.tower(12,40,14,18);
vx.tower(51,40,14,18);
vx.house(28,43,14,10,16,11);
vx.cart(18,34,15,9);
vx.ranger(47,34,15,1);
foreach(i in [25,48]) vx.lamp(i,26,14);
foreach(i in [8,19,31,46,58]) vx.pine(i,55,14,5);
vx.tree(8,25,14,5);
vx.tree(59,26,14,5);
vx.planter(28,41,14,6,13);
vx.planter(43,41,14,6,11);
foreach(i in [8,55,66]) {
    vx.rock(i,10,4,4);
    vx.crystal(i+2,12,10,7);
}
