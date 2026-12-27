// Solid fit gauge only. USB edge at y=0. Clip allowance excluded.
w=25; h=30; t=15; r=4;
$fn=64;
linear_extrude(t) hull()
  for(x=[r,w-r], y=[r,h-r]) translate([x,y]) circle(r);
