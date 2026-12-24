# Floor plan of rev C, to scale, beside rev B's outline. Blocks are areas to aim for, not a layout.
S=8  # px per mm
W,H=85,45
def r(x,y,w,h,label,fill="#fff",sub=""):
    cx=x+w/2; cy=y+h/2
    t=f'<rect x="{x*S}" y="{y*S}" width="{w*S}" height="{h*S}" fill="{fill}" stroke="#111" stroke-width="1.5"/>'
    t+=f'<text x="{cx*S}" y="{cy*S+(0 if sub else 5)}" text-anchor="middle" font-size="14" font-weight="600">{label}</text>'
    if sub: t+=f'<text x="{cx*S}" y="{cy*S+17}" text-anchor="middle" font-size="11" fill="#444">{sub}</text>'
    return t
ox,oy=40,70
body=''
# rev B outline for scale
body+=f'<rect x="{0}" y="{0}" width="{110*S}" height="{50*S}" fill="none" stroke="#999" stroke-dasharray="8 6" stroke-width="1.5"/>'
body+=f'<text x="{110*S-6}" y="{50*S-8}" text-anchor="end" font-size="13" fill="#777">rev B outline, 110 x 50 mm</text>'
body+=f'<rect x="0" y="0" width="{W*S}" height="{H*S}" fill="#f3f1ea" stroke="#111" stroke-width="2.5"/>'
body+=r(0,9.75,6.5,25.5,"","#ddd")  # antenna keep-out
body+=f'<text x="{3.25*S}" y="{22.5*S}" text-anchor="middle" font-size="11" fill="#444" transform="rotate(-90 {3.25*S} {22.5*S})">antenna, no copper</text>'
body+=r(6.5,13.5,19.5,18,"ESP32","#fff","WROOM-32E, 16 MB")
body+=r(2,1,12,7.5,"USB-C","#fff")
body+=r(15,1,12,9,"USB bridge","#fff","CH340C")
body+=r(2,36,7,7,"BOOT","#fff"); body+=r(10,36,7,7,"RESET","#fff")
body+=r(18.5,35,9,8,"LED","#fff","and pads")
body+=r(28.5,1,13,12,"GPS","#e8f1ff","receiver")
body+=r(42.5,1,6,6,"u.FL","#e8f1ff")
body+=r(28.5,14.5,8,8,"motion","#e8f1ff","chip")
body+=r(28.5,24,15,19,"card slot","#f6f6f6","footprint, empty")
body+=r(38,14.5,12,8,"ADC","#fff","ADS1115")
body+=r(50,1,13,12,"dividers","#fff","0.1 %")
body+=r(45,24,14,19,"RS-232","#fff","for AiM")
body+=r(51.5,14.5,11.5,8,"K, L","#fff","drivers")
body+=r(60.5,24,10,19,"pull-ups","#fff","2 x 510 Ω")
body+=r(64.5,1,10.5,21.5,"3.3 V","#fff","buck")
body+=r(71.5,24,3.5,19,"","#ffe9c9")
body+=f'<text x="{73.25*S}" y="{33.5*S}" text-anchor="middle" font-size="11" transform="rotate(-90 {73.25*S} {33.5*S})">fuses, TVS, diode</text>'
# terminals
names=["WB1-","WB1","WB2-","WB2","ECU GND","L","K","AiM GND","AiM","GND","+12V"]
ty=3.25
for i,n in enumerate(names):
    body+=f'<rect x="{76*S}" y="{(ty+i*3.5)*S}" width="{9*S}" height="{3.5*S}" fill="#cfe8cf" stroke="#111" stroke-width="1"/>'
    body+=f'<text x="{(W+1.5)*S}" y="{(ty+i*3.5+2.4)*S}" font-size="12">{n}</text>'
for (x,y) in [(3,3.2+0),(72,43.0)]: pass
body+=f'<circle cx="{21*S}" cy="{4*S+0}" r="0" />'
for (x,y) in [(24,40.5),(62,4.0)]: pass
holes=[(3.2,41.8),(81.8-9.5,3.2)]
svg=f'''<svg xmlns="http://www.w3.org/2000/svg" width="{110*S+ox+90}" height="{50*S+oy+50}" font-family="Barlow, Arial, sans-serif">
<rect width="100%" height="100%" fill="#fff"/>
<text x="{ox}" y="34" font-size="22" font-weight="700">16M Box rev C: floor plan, 85 x 45 mm</text>
<text x="{ox}" y="56" font-size="13" fill="#555">To scale. Blocks are areas to aim for, not a layout. Blue is new in rev C. Wires enter from the right.</text>
<g transform="translate({ox},{oy})">{body}</g></svg>'''
open('rev-c-plan.svg','w').write(svg)
