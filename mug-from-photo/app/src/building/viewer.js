// The mug on a table, drawn with WebGL directly: a calm, satin ceramic in one soft light,
// baked ambient occlusion, a soft shadow, the photo's print on the outside. The print and the
// colours read from the photo carry the look; the shading stays quiet under them.
// The print is projected from the photo while drawing (the same projection as
// print-texture.js, per pixel), so nothing has to be worked out before the mug appears.
// A new mug "prints" up from the table, seen first from the photo's own angle, then turns
// slowly until you take over. It draws only while something moves. (A general 3D library
// is ~700 KB for what is three small shaders here.)

import { radiusAt } from "../description/mug.js";
import { machineMesh, clearanceFor, COUNTER, FOOTPRINT } from "./espresso-machine.js";

// The scene: a table in a restaurant in the evening, its lamps out of focus behind. One warm
// lamp (SUN_DIR, fixed in the room; "sun" in the code) shines from above, behind and to the
// left, and lights a pool on the table round the mug (gobo, in millimetres, in the plane facing
// it), with the mug's own shadow from a depth map drawn from the lamp (sunShade). Shared by the
// mug, the table and nothing else.
const SUN_GLSL = `
uniform vec3 sun;uniform mat4 sunVP;uniform highp sampler2DShadow sunShadow;
const vec3 SUNC=vec3(1.,.78,.52);                          // the lamp, warm
float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float s=0.,a=.5;for(int i=0;i<4;i++){s+=a*noise(p);p=p*2.03+17.;a*=.5;}return s;}
float gobo(vec3 p){
  vec3 A=normalize(cross(sun,vec3(0,0,1))),B=cross(A,sun);vec2 q=vec2(dot(p,A),dot(p,B));
  return mix(.18,1.,1.-smoothstep(170.,520.,length(q)));}
float sunShade(vec3 p){
  vec4 s=sunVP*vec4(p,1.);vec3 c=s.xyz/s.w*.5+.5;
  if(any(lessThan(c,vec3(0)))||any(greaterThan(c,vec3(1))))return 1.;
  float t=0.;for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++)t+=texture(sunShadow,vec3(c.xy+vec2(i,j)*.0055,c.z-.002));
  return t/9.;}
`;

// The photographed room, for the backdrop and for what the glaze reflects: a band of a panorama
// (ROOM_BAND, degrees of elevation), blurred as a lens would (make-scene.py). It is seen lifted
// by ROOM_LIFT, as if from lower down: the camera looks down at the mug, and behind it should be
// the room's lamps and walls, not its floor. envMix fades it in once loaded (0 before).
const ROOM_GLSL = `
uniform sampler2D roomTex;uniform float envMix,yaw;
const vec2 ROOM_BAND=vec2(-50.,70.);const float ROOM_LIFT=20.;
vec3 roomAt(vec3 d,float lod){
  float e=degrees(asin(clamp(d.z,-1.,1.)))+ROOM_LIFT;
  vec2 uv=vec2(fract(atan(d.y,d.x)/6.2831853+.5+yaw),clamp((ROOM_BAND.y-e)/(ROOM_BAND.y-ROOM_BAND.x),0.,1.));
  return textureLod(roomTex,uv,lod).rgb;}
`;

const MUG_VS = `#version 300 es
in vec3 p;in vec3 n;in vec2 uv;in float light;in float region;
uniform mat4 vp;uniform float aoFade;
out vec3 wp;out vec3 wn;out vec2 tuv;out float ao;flat out int reg;
void main(){wp=p;wn=n;tuv=uv;ao=mix(1.,light,aoFade);reg=int(region+.5);gl_Position=vp*vec4(p,1.);}`;

const MUG_FS = `#version 300 es
precision highp float;
in vec3 wp;in vec3 wn;in vec2 tuv;in float ao;flat in int reg;
uniform vec3 eye,L,colors[4];uniform float clipZ,height,mouth;uniform int printMode;uniform sampler2D print,edges;
uniform float prof[16];uniform vec4 camA,camB;uniform vec2 photoSize;
out vec4 o;
${SUN_GLSL}
${ROOM_GLSL}
// Lengths in millimetres (height: the mug's; mouth: the opening's inner radius), colours linear.
// A calm, satin ceramic: the photo's print and colours are the look, and the light only says
// where the form turns. The light (L) comes from just over the viewer's shoulder, so the side
// facing you comes out much as it was read, and the form shows towards the edges.
const vec3 LIT=vec3(1.07,1.02,.94);                        // the side towards the light, warm as the room
const vec3 SHADE=vec3(.52,.49,.47);                        // the side away from it, warmed by the wood, never dark
const float WRAP=.7;                                       // how far the light wraps round: broad, soft shading
const float SHEEN=.03;                                     // a satin glaze's faint, broad sheen
const float REFLECT=.45;                                   // how much of the room the glaze reflects
const float FALLOFF=.8;                                    // how dim the outside gets where it turns edge-on
const float SUNLIGHT=.7;                                   // how strong the sun is beside the soft light
vec3 lin(vec3 c){return pow(c,vec3(2.2));}
// mug.js's radiusAt: Catmull-Rom through the 16 profile radii.
float radiusAt(float t){
  float x=clamp(t,0.,1.)*15.;int i=min(int(floor(x)),14);float u=x-float(i);
  float p0=prof[max(i-1,0)],p1=prof[i],p2=prof[min(i+1,15)],p3=prof[min(i+2,15)];
  return .5*(2.*p1+(-p0+p2)*u+(2.*p0-5.*p1+4.*p2-p3)*u*u+(-p0+3.*p1-3.*p2+p3)*u*u*u);}
// print-texture.js's projection: where the photo sees the outer wall at height z, through the
// fitted camera (camA: axis, baseY, heightPx, cos tilt; camB: tilt, perspective, facing side,
// how near), in the photo's texture coordinates. s: the sine of the angle from the handle's
// plane (towards the camera), c: its cosine (towards the handle).
vec2 photoAt(float z,float s,float c){
  float st=sin(camB.x),m=1./(1.-camB.w*(z-.5)*st),m0=1./(1.+camB.w*.5*st);
  float r=radiusAt(z)*camA.z*m,sinHere=sin(camB.x+camB.y*(.5-z));
  return vec2(camA.x+camB.z*r*c,camA.y-camA.z*camA.w*((z-.5)*m+.5*m0)+r*s*sinHere)/photoSize;}
// The back shows the front turned half round, as a print on both sides of a mug is (so words
// read the right way), not mirrored. Towards the outline the photo sees the wall edge-on: the
// print fades there into its edge colour (print-texture.js edgeColours: per height, the
// print's own colour by the edge of what the photo shows well, or the glaze colour where that
// is unsure), so stripes and a background carry on round the sides rather than being smeared.
vec3 projected(){
  float a=tuv.x*6.2831853,z=1.-tuv.y,sa=sin(a),ca=cos(a)>=0.?1.:-1.;
  float toward=-camB.z*sa,s=abs(sa),c=toward>=0.?ca:-ca; // towards the camera (or, on the back, the front's way); which edge
  float sp=max(s,.3);vec2 p=photoAt(z,sp,c*sqrt(1.-sp*sp));
  float w=smoothstep(.12,.62,s)*(all(greaterThanEqual(p,vec2(0)))&&all(lessThan(p,vec2(1)))?1.:0.);
  return mix(lin(texture(edges,vec2(.5,1.-z)).rgb),lin(texture(print,p).rgb),w);}
// Inside the cup a ray from here either leaves through the mouth or meets the wall across:
// the height where it meets the wall (taken as the mouth's cylinder), above the rim if it gets out.
float wallHit(vec3 d){
  vec2 p=wp.xy;float rc=max(mouth,length(p)+.05),a=dot(d.xy,d.xy),b=dot(p,d.xy),c=dot(p,p)-rc*rc;
  return wp.z+d.z*(-b+sqrt(max(b*b-a*c,0.)))/max(a,1e-5);}
// Only the brightest values are rolled off (the shoulder of Khronos' PBR Neutral, without its
// toe): below that a colour stays as it was read from the photo.
vec3 tone(vec3 c){
  float p=max(c.r,max(c.g,c.b));if(p<.8)return c;
  float d=.2;float q=1.-d*d/(p+d-.8);float g=1./(.15*(p-q)+1.);return mix(c*q/p,vec3(q),1.-g);}
void main(){
  if(wp.z>clipZ)discard;
  vec3 base=reg!=0||printMode==0?colors[reg]:printMode==2?projected():lin(texture(print,tuv).rgb);
  if(!gl_FrontFacing){o=vec4(pow(tone(base*.3),vec3(1./2.2)),1.);return;}
  vec3 N=normalize(wn),V=normalize(eye-wp);
  // The inner wall is the outer one offset inwards, its slope kinked where the profile's
  // pieces meet, which shades as rings down the inside: its normal from the profile's own
  // smooth slope instead (where the mesh agrees, so the floor's curve keeps its own).
  if(reg==1){
    float t=wp.z/height,slope=(radiusAt(t+.004)-radiusAt(t-.004))/.008;
    vec3 S=normalize(vec3(-normalize(wp.xy+1e-5),slope));N=normalize(mix(N,S,smoothstep(.95,.99,dot(N,S))));}
  // Light: one soft light wrapped far round the form, from the shade's cool grey to just over
  // the colour itself, and the baked occlusion (gentle outside). The inside is a hollow: a
  // little darker than the outside from the rim down, more so towards the floor, and the rim
  // keeps some of the light off the wall nearest it, softly.
  float d=clamp((dot(N,L)+WRAP)/(1.+WRAP),0.,1.),occ=ao;
  if(reg==1){
    float pen=1.+.4*(height-wp.z);
    d*=mix(.4,1.,smoothstep(height-pen,height+pen,wallHit(L)));
    occ=mix(.4,1.,(ao-.16)/.84)*mix(.9,.62,smoothstep(0.,.55*height,height-wp.z));}
  vec3 c=base*mix(SHADE,LIT,d)*occ;
  // Studio falloff: the outside dims softly where it turns away from the eye, as under a large
  // soft light. It rounds the form and lets the print's sides, where the photo saw the wall
  // edge-on and is least sure, recede rather than catch the eye.
  if(reg!=1)c*=mix(FALLOFF,1.,smoothstep(0.,.6,max(dot(N,V),0.)));
  // The morning sun on top: warm where it reaches through the window and the leaves, nothing
  // where the mug shades itself (the handle on the wall, the wall on the inside).
  c+=base*SUNC*SUNLIGHT*max(dot(N,sun),0.)*gobo(wp)*sunShade(wp+N*.8)*occ;
  // A satin glaze: a faint, broad sheen towards the light, nothing that sits on the print.
  c+=SHEEN*pow(max(dot(N,normalize(L+V)),0.),12.)*occ;
  // The room in the glaze: its lamps and walls, softened a little more (satin), strongest
  // where the wall is seen at a glance (Fresnel), not inside, where the walls hide it.
  if(envMix>0.&&reg!=1){
    float fres=.05+.95*pow(1.-max(dot(N,V),0.),4.);
    c+=envMix*REFLECT*fres*occ*pow(roomAt(reflect(-V,N),1.5),vec3(2.2));}
  o=vec4(pow(tone(c),vec3(1./2.2)),1.);}`;

// The table (a soft pool of light the mug stands in, its shadow and the contact under the base)
// and the printing ring.
const FLAT_VS = `#version 300 es
in vec3 q;uniform mat4 vp;uniform vec4 place;out vec2 g;out vec3 wq;
void main(){g=q.xy;wq=vec3(q.xy*(place.w+q.z)+place.xy,place.z);gl_Position=vp*vec4(wq,1.);}`;

const FLAT_FS = `#version 300 es
precision highp float;
in vec2 g;in vec3 wq;uniform int mode;uniform sampler2D shadow;uniform float baseR,extent;uniform vec4 tint;uniform vec3 wood,eyeAt;uniform float poolR,envMix;uniform sampler2D woodTex;uniform vec2 rot;uniform vec4 foot;out vec4 o;
${SUN_GLSL}
const float TABLE_AMBIENT=.42,TABLE_SUN=1.25;
const float WOOD_PX=768.;                                  // the wood picture's size, pixels
const float OAK_MM=950.;                                   // how much table one copy of the oak photo covers
void main(){
  if(mode==1){o=tint;return;}
  // The coffee in the mug: dark in the middle, crema towards the wall, swirled; the room's light
  // on it where it is seen flat (Fresnel) and the sun's glint, through the window and the leaves
  // and not where the wall shades it.
  if(mode==4){
    float r=length(g);if(r>1.)discard;
    float swirl=fbm(vec2(atan(g.y,g.x)*1.6+r*5.,r*7.));
    vec3 c=mix(vec3(.13,.075,.04),vec3(.5,.32,.17),smoothstep(.55,.98,r+.18*(swirl-.5)));
    vec3 V=normalize(eyeAt-wq),R=reflect(-V,vec3(0,0,1));
    float fres=.04+.5*pow(1.-max(V.z,0.),5.),lit=sunShade(wq+vec3(0,0,.5));
    c=mix(c,vec3(.95,.9,.82),fres)+SUNC*pow(max(dot(R,sun),0.),220.)*2.5*gobo(wq)*lit;
    c*=mix(.55,1.,lit)*(1.-.35*smoothstep(.85,1.,r));
    o=vec4(c,1.);return;}
  // The table: light oak with a fine grain (in millimetres, so it turns with the mug), in the
  // room's soft light and the sun through the window (the mug's long shadow in it), running off
  // into the room behind with no edge to see; it also fades before any edge of the canvas.
  if(mode==2){
    // The counter turns with the machine (rot), so its grain stays put while the mug turns.
    vec2 w0=g*poolR,w=vec2(rot.x*w0.x+rot.y*w0.y,-rot.y*w0.x+rot.x*w0.y);float r=length(g);
    // Grain: a few waves across the boards, bent by slow ones along them; each fades out where it
    // gets finer than about two pixels (fwidth), so far off the wood goes plain rather than stripy.
    float px=fwidth(w.x),u=w.x+3.*sin(w.y*.031)+1.2*sin(w.y*.11+w.x*.02);
    float grain=.009*sin(u*.5)*(1.-smoothstep(.8,2.,px*.5))+.006*sin(u*1.7+sin(w.y*.07))*(1.-smoothstep(.8,2.,px*1.7))+.003*sin(u*4.3)*(1.-smoothstep(.8,2.,px*4.3));
    vec3 p=wq;
    // The photographed wood, out of focus away from the mug as in a photo with little depth of
    // field, the focus at the mug. Blur on a photo is round on the screen, so the level is
    // taken from the pixel's longest reach into the wood (not filtered along the view, which
    // would keep the far grain sharp as streaks), and coarser the further from the mug.
    vec2 tw=w/OAK_MM;float reach=max(length(dFdx(tw)),length(dFdy(tw)))*WOOD_PX;
    vec3 photo=textureLod(woodTex,tw,log2(max(reach,1.))+clamp((r*poolR-60.)/70.,0.,3.)).rgb*1.12;
    vec3 c=mix(wood*(1.+grain),photo,envMix)*(TABLE_AMBIENT+TABLE_SUN*sun.z*SUNC*gobo(p)*sunShade(p));
    // The machine's soft shadow round its foot (foot: its x half width, front, back).
    vec2 q=vec2(abs(w.x),w.y);float out_=length(max(vec2(q.x-foot.x,max(foot.y-q.y,q.y-foot.z)),0.));
    c*=mix(.3,1.,smoothstep(0.,70.,out_));
    float a=1.-smoothstep(.45,1.,r);o=vec4(c*a,a);return;}
  float r=length(g)*extent;
  float a=.5*(1.-smoothstep(baseR*.7,baseR*1.3,r));
  a*=1.-smoothstep(.75,1.,length(g));
  o=vec4(0.,0.,0.,a);}`;

// The room behind, drawn first over the whole canvas: for each pixel the direction it looks in
// (from the inverse of the view), a warm wall, lighter above, the window's glow towards the sun,
// and out-of-focus lights (bokeh) fixed in the room, so they slide past as the view turns. A
// soft vignette last.
const ROOM_VS = `#version 300 es
in vec3 q;out vec2 ndc;void main(){ndc=q.xy;gl_Position=vec4(q.xy,.9999,1.);}`;
const ROOM_FS = `#version 300 es
precision highp float;
in vec2 ndc;uniform mat4 inv;uniform vec3 eye,sun;out vec4 o;
${ROOM_GLSL}
float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
void main(){
  vec4 f=inv*vec4(ndc,1.,1.);vec3 d=normalize(f.xyz/f.w-eye);
  float el=d.z,az=atan(d.y,d.x);
  vec3 c=mix(vec3(.86,.78,.68),vec3(.97,.93,.87),smoothstep(-.2,.5,el));
  float toward=max(dot(normalize(d.xy),normalize(sun.xy)),0.);
  float glow=pow(toward,10.)*smoothstep(-.1,.3,el)*(1.-smoothstep(.6,.95,el));
  c+=vec3(1.,.92,.78)*glow*.35;
  vec2 g=vec2(az*4.,el*6.);
  for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++){
    vec2 cell=floor(g)+vec2(i,j);if(hash(cell)<.45)continue;
    vec2 at=cell+vec2(hash(cell+1.7),hash(cell+3.1));float r=.16+.22*hash(cell+5.3);
    float disc=1.-smoothstep(r*.7,r,length(g-at));
    vec3 tint=mix(vec3(1.,.86,.62),vec3(.86,.94,.72),hash(cell+7.9));
    c+=tint*disc*(.05+.14*glow+.06*smoothstep(.0,.4,el));}
  c=mix(c,roomAt(d,0.),envMix);
  c*=1.-.22*smoothstep(.5,1.5,length(ndc*vec2(.9,1.1)));
  o=vec4(c,1.);}`;
// Steam over the coffee: a sheet facing the camera above the rim, thin wisps of drifting noise
// rising and widening, faint and warm-white (premultiplied). It moves only while time does.
const STEAM_VS = `#version 300 es
in vec3 q;uniform mat4 vp;uniform vec3 base,right;uniform vec2 size;out vec2 s;
void main(){s=q.xy*.5+.5;vec3 p=base+right*q.x*size.x*.5+vec3(0,0,1)*s.y*size.y;gl_Position=vp*vec4(p,1.);}`;
const STEAM_FS = `#version 300 es
precision highp float;
in vec2 s;uniform float time,strength;out vec4 o;
float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}
void main(){
  vec2 p=vec2((s.x-.5)*(1.+s.y*1.4),s.y);
  float bend=sin(p.y*5.-time*.7)*.07*p.y+(noise(vec2(p.y*2.-time*.25,time*.1))-.5)*.25*p.y;
  float wisp=noise(vec2((p.x+bend)*7.,p.y*2.5-time*.5));
  wisp=smoothstep(.55,.9,wisp)*smoothstep(.0,.12,s.y)*(1.-smoothstep(.45,1.,s.y))*(1.-smoothstep(.15,.5,abs(p.x+bend)));
  float a=wisp*strength;o=vec4(vec3(1.,.97,.93)*a,a);}`;

// The mug seen from the sun, depth only, for its shadow.
// The espresso machine (espresso-machine.js), turned with the camera (rot: cos, sin of the
// turn) so that it stays put while the mug turns on its tray. Each material in one place:
// metals mirror the room (rougher ones more blurred) and, looking down, the dark counter;
// the rest is lit by the room and the lamp. The gauge's face is drawn here, under glass.
const MACHINE_VS = `#version 300 es
in vec3 p;in vec3 n;in vec2 uv;in float material;in float ao;
uniform mat4 vp;uniform vec2 rot;
out vec3 wp;out vec3 wn;out vec2 tuv;out float occ;flat out int mat;
vec3 turn(vec3 v){return vec3(rot.x*v.x-rot.y*v.y,rot.y*v.x+rot.x*v.y,v.z);}
void main(){wp=turn(p);wn=turn(n);tuv=uv;occ=ao;mat=int(material+.5);gl_Position=vp*vec4(wp,1.);}`;
const MACHINE_FS = `#version 300 es
precision highp float;
in vec3 wp;in vec3 wn;in vec2 tuv;in float occ;flat in int mat;
uniform vec3 eye;out vec4 o;
${SUN_GLSL}
${ROOM_GLSL}
vec3 tone(vec3 c){
  float p=max(c.r,max(c.g,c.b));if(p<.8)return c;
  float d=.2;float q=1.-d*d/(p+d-.8);float g=1./(.15*(p-q)+1.);return mix(c*q/p,vec3(q),1.-g);}
const vec3 COUNTER_SEEN=vec3(.05,.025,.013);               // the dark wood, as the metal sees it below
const float ENV_SAT=.45;                                   // the room's colour in the metal: steel stays steel
vec3 env(vec3 d,float lod){
  vec3 c=envMix>0.?pow(roomAt(d,lod),vec3(2.2)):vec3(.55,.45,.36);
  c=mix(vec3(dot(c,vec3(.3,.59,.11))),c,ENV_SAT)*1.15;
  return mix(c,COUNTER_SEEN,smoothstep(-.05,-.35,d.z));}
// The gauge: a cream dial, ticks every bar to 16, the red zone over 12, a needle on 9.
vec3 dial(vec2 q){
  float r=length(q),a=atan(q.x,q.y);                       // 0 straight up, clockwise positive
  vec3 c=vec3(.92,.89,.82);
  float t=(a+2.36)/4.72*16.;                               // bars, -135 to +135 degrees
  if(abs(a)<2.36){
    float tick=abs(fract(t+.5)-.5),major=mod(floor(t+.5),4.)<.5?1.:0.;
    c=mix(c,vec3(.08),step(tick,.035+.03*major)*step(.62-.1*major,r)*step(r,.8));
    c=mix(c,vec3(.75,.12,.08),step(12.,t)*step(.82,r)*step(r,.88));}
  float na=(9./16.)*4.72-2.36;vec2 nd=vec2(sin(na),cos(na));
  float along=dot(q,nd),off=abs(dot(q,vec2(nd.y,-nd.x)));
  c=mix(c,vec3(.7,.1,.06),step(off,.018*(1.-along*.6))*step(-.12,along)*step(along,.74));
  c=mix(c,vec3(.12),step(r,.07));
  return c;}
void main(){
  vec3 N=normalize(wn),V=normalize(eye-wp);if(dot(N,V)<0.)N=-N;
  vec3 R=reflect(-V,N);float nv=max(dot(N,V),0.);
  vec3 base;float metal=0.,rough=.4;
  if(mat==0){base=vec3(.9,.9,.92);metal=1.;rough=.03;}
  else if(mat==1){base=vec3(.78,.78,.8);metal=1.;rough=.42;
    base*=.94+.06*hash(vec2(floor(tuv.y*900.),floor(tuv.x*6.)));}  // brushed: fine lines along
  else if(mat==2){base=vec3(.02);rough=.3;}
  else if(mat==3){float g=fbm(vec2(tuv.y*40.,tuv.x*3.));base=mix(vec3(.10,.045,.02),vec3(.2,.1,.05),g);rough=.25;}
  else if(mat==4){base=pow(dial(tuv*2.-1.),vec3(2.2));rough=.6;}
  else if(mat==5){base=vec3(.02);rough=.8;}
  else if(mat==6){base=vec3(.8,.78,.74);rough=.12;}
  else{base=vec3(.012);rough=.5;}
  float lit=sunShade(wp+N*.8)*gobo(wp);
  vec3 F0=metal>0.?base:vec3(.04),F=F0+(1.-F0)*pow(1.-nv,5.)*(1.-rough);
  vec3 c=env(R,rough*8.)*F;
  c+=SUNC*pow(max(dot(R,sun),0.),mix(900.,30.,rough))*mix(6.,1.,rough)*lit*F;
  if(metal==0.)c+=base*(1.-F)*(env(N,8.)*.9+SUNC*max(dot(N,sun),0.)*1.1*lit);
  if(mat==4)c=mix(c,env(R,0.)*.9,.06+.5*pow(1.-nv,5.));   // the glass over the dial
  o=vec4(pow(tone(c*occ),vec3(1./2.2)),1.);}`;

// The coffee running from the spouts into the mug: a thin sheet facing the camera from a spout's
// tip down to the coffee (or the floor), dark espresso lit on one side, with ripples running
// down it. flow thins it to nothing as the pour ends. Hidden where the mug's wall is in front.
const STREAM_VS = `#version 300 es
in vec3 q;uniform mat4 vp;uniform vec3 top,right;uniform float bottom,width;out vec2 s;out float along;
void main(){vec3 p=vec3(top.xy,mix(bottom,top.z,(q.y+1.)*.5))+right*q.x*width;s=q.xy;along=top.z-p.z;gl_Position=vp*vec4(p,1.);}`;
const STREAM_FS = `#version 300 es
precision highp float;in vec2 s;in float along;uniform float time,flow;out vec4 o;
void main(){
  float wob=.7+.3*sin(along*.35-time*38.)*sin(along*.11+time*9.);
  float a=(1.-smoothstep(wob*flow*.5,wob*flow,abs(s.x)))*smoothstep(0.,.08,flow);
  vec3 c=mix(vec3(.13,.06,.02),vec3(.6,.36,.17),.55*smoothstep(-.1,.7,-s.x));
  o=vec4(c*a,a);}`;

const DEPTH_VS = `#version 300 es
in vec3 p;uniform mat4 sunVP;out float z;void main(){z=p.z;gl_Position=sunVP*vec4(p,1.);}`;
const DEPTH_FS = `#version 300 es
precision highp float;in float z;uniform float clipZ;out vec4 o;void main(){if(z>clipZ)discard;o=vec4(1.);}`;
// The lamp, fixed to the machine (its front towards -y): high, from the front left, so the
// mug's shadow falls back on the grille and the machine's chrome catches it. FACING: the
// camera looks at the machine from this far round to its right (radians); the mug turns.
const SUN_DIR = [-0.5, -0.5, 0.71], SHADOW_MAP = 1024, FACING = 0.35;

const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
// Staged like a product photo: the mug a little smaller in the frame (FRAME: half the view's
// height as a share of the mug's size), on a light oak table POOL times the mug's size across
// (WOOD, sRGB) that runs off into the room.
const COFFEE = 0.88, STEAM = 0.55; // how full the mug is when poured, how visible the steam
// Pouring (setCoffee): the coffee falls from the spouts (FALL_MS), the mug fills (POUR_MS), the
// streams thin out (STOP_MS); emptying takes DRAIN_MS. SPOUTS: the tips, on the machine (mm).
const FALL_MS = 260, POUR_MS = 2400, STOP_MS = 350, DRAIN_MS = 450, SPOUTS = [[-10, 8], [10, 8]], STREAM_MM = 1.7;
// The camera: its height over the mug as a new mug settles, and how far the angle control
// (steer) may take it, up and down (PHI) and round the machine (ORBIT: to the left, to the
// right; less to the left, where the portafilter's handle would come between it and the mug).
// Dragging the mug only turns the mug; only the angle control moves the camera.
// GLIDE: as a mug settles the camera drifts round it, slowing to a stop (ms, radians per ms at
// the start), so the mug, the machine and the room part in depth for a moment.
const GLIDE = { ms: 1500, speed: 0.00028 };
const SETTLED_PHI = 0.32, PHI = [0.04, 0.62], ORBIT = [-0.55, 1.05], STEER = 0.0014; // STEER: radians per ms at full tilt
const FRAME = 0.8, POOL = 3, WOOD = [0.9, 0.82, 0.7], COUNTER_MM = 1000; // the counter reaches at least this far
// The photographed setting (Poly Haven, CC0; made by publishing/make-scene.py): a restaurant
// at night as a blurred panorama and a dark wood table, about 110 KB together, fetched as the
// page starts. Until they are in, the painted room and table stand in; then they fade over.
// ROOM_YAW turns the panorama so its brightest lamps are behind the mug as it settles.
const SCENE = { room: "scene/room.webp", table: "scene/table.webp" }, ROOM_YAW = -0.42, SCENE_FADE = 600;
const still = matchMedia("(prefers-reduced-motion: reduce)");

export function createViewer(canvas, { tint = [0.07, 0.07, 0.07, 0.9] } = {}) {
  const gl = canvas.getContext("webgl2", { antialias: true, premultipliedAlpha: true, preserveDrawingBuffer: false });
  if (!gl) throw new Error("WebGL 2 saknas");
  // Shaders compile in the background (KHR_parallel_shader_compile): nothing asks for the
  // result until the first mug is shown, so creating the viewer early never blocks the page.
  gl.getExtension("KHR_parallel_shader_compile");
  const mugProgram = program(gl, MUG_VS, MUG_FS), flatProgram = program(gl, FLAT_VS, FLAT_FS);
  const roomProgram = program(gl, ROOM_VS, ROOM_FS), depthProgram = program(gl, DEPTH_VS, DEPTH_FS), steamProgram = program(gl, STEAM_VS, STEAM_FS);
  const machineProgram = program(gl, MACHINE_VS, MACHINE_FS), streamProgram = program(gl, STREAM_VS, STREAM_FS);
  let u = null, f = null, rm = null, dp = null, st = null, mc = null, sp = null, quad = null, ring = null, sunMap = null;
  let sun = norm3(SUN_DIR), machine = null; // machine: { clearance, vao, buffers, count }
  const ringPts = [];
  for (let i = 0; i <= 96; i++) { const a = (i / 96) * 2 * Math.PI; ringPts.push(Math.cos(a), Math.sin(a), 0, Math.cos(a), Math.sin(a), 1); }
  const init = () => {
    if (u) return;
    linked(gl, mugProgram); linked(gl, flatProgram); linked(gl, roomProgram); linked(gl, depthProgram); linked(gl, steamProgram); linked(gl, machineProgram); linked(gl, streamProgram);
    mc = uniforms(gl, machineProgram); sp = uniforms(gl, streamProgram);
    u = uniforms(gl, mugProgram); f = uniforms(gl, flatProgram); rm = uniforms(gl, roomProgram); dp = uniforms(gl, depthProgram); st = uniforms(gl, steamProgram);
    sunMap = depthTarget(gl, SHADOW_MAP);
    // Unit shapes: a quad for the table, a ring (inner and outer edge) for printing.
    quad = vao(gl, flatProgram, { q: [new Float32Array([-1, -1, 0, 1, -1, 0, -1, 1, 0, 1, 1, 0]), 3] });
    ring = vao(gl, flatProgram, { q: [new Float32Array(ringPts), 3] });
  };
  gl.enable(gl.DEPTH_TEST);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  const aniso = gl.getExtension("EXT_texture_filter_anisotropic");
  let roomTex = null, oakTex = null, sceneAt = 0;
  const picture = (url) => fetch(new URL(url, document.baseURI)).then((r) => (r.ok ? r.blob() : Promise.reject(r.status))).then((b) => createImageBitmap(b));
  Promise.all([picture(SCENE.room), picture(SCENE.table)]).then(([room, oak]) => {
    roomTex = sceneTexture(gl, room, false); oakTex = sceneTexture(gl, oak, true);
    room.close(); oak.close();
    sceneAt = performance.now();
    kick();
  }, (e) => console.warn("SeeKopp: the photographed setting did not load; the painted one stays", e));

  let mug = null;            // { vao, count, colors, shadowTex, printTex, edgeTex, baseR, extent, z, radius(h) }
  let showPrint = true;      // the photo's print on the mug, or its glaze colours only (setPrint)
  // The coffee: empty unless asked (setCoffee). level runs 0 (empty) to 1 (poured) from where it
  // was when the button was pressed; flow is the streams from the spouts (0 none, 1 full), and
  // fallen how far down they have reached (0 to 1).
  const coffee = { on: false, level: 0, from: 0, at: 0, flow: 0, fallen: 1 };
  let clipZ = 1e9, ringAt = null;
  // theta: the camera round the mug; orbit: the camera round the machine (0 straight on).
  const view = { theta: 0, phi: SETTLED_PHI, orbit: 0, dist: 300, target: [0, 0, 30], spin: 0 };
  let steering = null; // { x, y } from -1 to 1 while the angle control is held
  let glide = 0;       // when the settling glide began, 0 when there is none
  let vel = { theta: 0, phi: 0 }, reveal = null, frame = 0, last = 0;

  const draw = () => {
    frame = 0;
    const now = performance.now(), dt = Math.min(now - (last || now), 50);
    last = now;
    if (reveal) reveal(now);
    if (glide && !reveal && !steering) {
      const t = (now - glide) / GLIDE.ms;
      if (t >= 1) glide = 0;
      else {
        const d = GLIDE.speed * (1 - t) * (1 - t) * dt, orbit = Math.min(view.orbit + d, ORBIT[1]);
        view.theta += orbit - view.orbit; view.orbit = orbit;
      }
    }
    if (steering && !reveal) {
      const orbit = Math.min(Math.max(view.orbit + steering.x * STEER * dt, ORBIT[0]), ORBIT[1]);
      view.theta += orbit - view.orbit; view.orbit = orbit;
      view.phi = Math.min(Math.max(view.phi - steering.y * STEER * 0.7 * dt, PHI[0]), PHI[1]);
    }
    if (!reveal && !dragging) {
      view.theta += vel.theta + view.spin * dt; view.phi = clampPhi(view.phi + vel.phi);
      vel.theta *= 0.9; vel.phi *= 0.9;
      if (Math.abs(vel.theta) < 1e-5) vel.theta = 0;
      if (Math.abs(vel.phi) < 1e-5) vel.phi = 0;
    }
    const w = canvas.width, h = canvas.height;
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (mug) {
      const { theta, phi, dist, target } = view;
      // Everything but the mug turns with the camera: the machine, the lamp, the counter and
      // the room stay where they are on screen, and the mug turns on its tray.
      const turn = theta - FACING - view.orbit, rot = [Math.cos(turn), Math.sin(turn)];
      sun = norm3([rot[0] * SUN_DIR[0] - rot[1] * SUN_DIR[1], rot[1] * SUN_DIR[0] + rot[0] * SUN_DIR[1], SUN_DIR[2]]);
      const yaw = ROOM_YAW - turn / (2 * Math.PI);
      const eye = [target[0] + dist * Math.sin(theta) * Math.cos(phi), target[1] - dist * Math.cos(theta) * Math.cos(phi), target[2] + dist * Math.sin(phi)];
      const vp = multiply(perspective((28 * Math.PI) / 180, w / Math.max(h, 1), dist * 0.1, dist * 4), lookAt(eye, target));

      // The mug from the sun, depth only: its shadow on the table and on itself.
      const reach = size * 1.4, from = target.map((v, i) => v + sun[i] * size * 3);
      const sunVP = multiply(ortho(reach, size * 0.2, size * 6), lookAt(from, target));
      gl.bindFramebuffer(gl.FRAMEBUFFER, sunMap.fbo);
      gl.viewport(0, 0, SHADOW_MAP, SHADOW_MAP);
      gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST); gl.colorMask(false, false, false, false);
      gl.useProgram(depthProgram);
      gl.uniformMatrix4fv(dp.sunVP, false, sunVP); gl.uniform1f(dp.clipZ, clipZ);
      gl.bindVertexArray(mug.vao); gl.drawArrays(gl.TRIANGLES, 0, mug.count);
      gl.colorMask(true, true, true, true);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, w, h);
      gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, sunMap.texture);
      const envMix = roomTex ? (still.matches ? 1 : Math.min((now - sceneAt) / SCENE_FADE, 1)) : 0;
      if (roomTex) { gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, roomTex); gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, oakTex); }

      // The room behind, over the whole canvas.
      gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
      gl.useProgram(roomProgram);
      gl.uniformMatrix4fv(rm.inv, false, invert(vp)); gl.uniform3fv(rm.eye, eye); gl.uniform3fv(rm.sun, sun);
      gl.uniform1i(rm.roomTex, 4); gl.uniform1f(rm.envMix, envMix); gl.uniform1f(rm.yaw, yaw);
      gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

      gl.useProgram(flatProgram);
      gl.uniformMatrix4fv(f.vp, false, vp);
      gl.disable(gl.DEPTH_TEST); gl.enable(gl.BLEND);
      gl.uniform1i(f.mode, 2);
      const pool = Math.max(size * POOL, COUNTER_MM);
      gl.uniform4f(f.place, 0, 0, COUNTER, pool);
      gl.uniform3f(f.wood, ...WOOD); gl.uniform1f(f.poolR, pool);
      gl.uniform2fv(f.rot, rot); gl.uniform4f(f.foot, FOOTPRINT.x, FOOTPRINT.front, FOOTPRINT.back, 0);
      gl.uniform3fv(f.sun, sun); gl.uniformMatrix4fv(f.sunVP, false, sunVP); gl.uniform1i(f.sunShadow, 3);
      gl.uniform1i(f.woodTex, 5); gl.uniform1f(f.envMix, envMix);
      gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

      // The machine on the counter, the mug on its tray.
      gl.enable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
      gl.useProgram(machineProgram);
      gl.uniformMatrix4fv(mc.vp, false, vp); gl.uniform2fv(mc.rot, rot); gl.uniform3fv(mc.eye, eye);
      gl.uniform3fv(mc.sun, sun); gl.uniformMatrix4fv(mc.sunVP, false, sunVP); gl.uniform1i(mc.sunShadow, 3);
      gl.uniform1i(mc.roomTex, 4); gl.uniform1f(mc.envMix, envMix); gl.uniform1f(mc.yaw, yaw);
      gl.bindVertexArray(machine.vao); gl.drawArrays(gl.TRIANGLES, 0, machine.count);

      // The soft shadow right under the mug, on the grille (over it, not into it).
      gl.useProgram(flatProgram);
      gl.enable(gl.BLEND); gl.depthMask(false);
      gl.uniform1i(f.mode, 0);
      gl.uniform4f(f.place, 0, 0, 0.3, mug.extent);
      gl.uniform1f(f.extent, mug.extent); gl.uniform1f(f.baseR, mug.baseR);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, mug.shadowTex); gl.uniform1i(f.shadow, 1);
      gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.depthMask(true); gl.disable(gl.BLEND);

      gl.useProgram(mugProgram);
      gl.uniformMatrix4fv(u.vp, false, vp);
      const fade = shading ? Math.min((performance.now() - shading) / 450, 1) : 1;
      if (fade >= 1) shading = 0;
      gl.uniform1f(u.aoFade, fade);
      gl.uniform3fv(u.eye, eye); gl.uniform3fv(u.L, keyLight(eye, target)); gl.uniform3fv(u["colors[0]"], mug.colors);
      gl.uniform3fv(u.sun, sun); gl.uniformMatrix4fv(u.sunVP, false, sunVP); gl.uniform1i(u.sunShadow, 3);
      gl.uniform1i(u.roomTex, 4); gl.uniform1f(u.envMix, envMix); gl.uniform1f(u.yaw, yaw);
      gl.uniform1f(u.clipZ, clipZ); gl.uniform1f(u.height, mug.z); gl.uniform1f(u.mouth, mug.mouth);
      gl.uniform1i(u.printMode, showPrint && mug.printTex ? mug.printMode : 0);
      gl.uniform1fv(u.prof, mug.projection?.profile ?? mug.profile); // the same mug's, the one the photo was fitted with
      if (mug.printMode === 2) {
        const c = mug.projection.camera;
        gl.uniform4f(u.camA, c.axis, c.baseY, c.heightPx, c.cosTilt);
        gl.uniform4f(u.camB, Math.asin(c.sinTilt), c.persp || 0, c.handleSide || 1, c.near || 0);
        gl.uniform2f(u.photoSize, c.width, c.height);
      }
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, mug.printTex); gl.uniform1i(u.print, 0);
      gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, mug.edgeTex); gl.uniform1i(u.edges, 2);
      gl.bindVertexArray(mug.vao); gl.drawArrays(gl.TRIANGLES, 0, mug.count);

      // The coffee, when poured and once the mug has printed up to it, and its steam.
      if (coffee.at) {
        const ms = now - coffee.at;
        if (still.matches) { coffee.level = coffee.on ? 1 : 0; coffee.flow = 0; coffee.at = 0; }
        else if (coffee.on) {
          const t = Math.min(Math.max((ms - FALL_MS) / POUR_MS, 0), 1);
          coffee.level = coffee.from + (1 - coffee.from) * t * (2 - t); // fast at first, slowing as it fills
          coffee.fallen = Math.min(ms / FALL_MS, 1) ** 2;
          coffee.flow = Math.max(0, 1 - Math.max(ms - FALL_MS - POUR_MS, 0) / STOP_MS);
          if (coffee.flow <= 0) coffee.at = 0;
        } else {
          const t = Math.min(ms / DRAIN_MS, 1);
          coffee.level = coffee.from * (1 - ease(t)); coffee.flow = 0;
          if (t >= 1) coffee.at = 0;
        }
      }
      const cup = coffee.level > 0.01 && mug.coffeeAt(coffee.level);
      if (cup && clipZ >= cup.z) {
        gl.useProgram(flatProgram);
        gl.uniform1i(f.mode, 4);
        gl.uniform4f(f.place, 0, 0, cup.z, cup.r);
        gl.uniform3fv(f.eyeAt, eye);
        gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        const back = norm3(eye.map((v, i) => v - target[i]));
        gl.useProgram(steamProgram);
        gl.enable(gl.BLEND); gl.depthMask(false);
        gl.uniformMatrix4fv(st.vp, false, vp);
        gl.uniform3f(st.base, 0, 0, mug.z * 0.92); gl.uniform3fv(st.right, norm3([-back[1], back[0], 0]));
        gl.uniform2f(st.size, cup.r * 2.6, mug.z * 1.1);
        gl.uniform1f(st.time, still.matches ? 0 : now / 1000); gl.uniform1f(st.strength, STEAM * coffee.level ** 3);
        gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        gl.depthMask(true); gl.disable(gl.BLEND);
      }
      if (coffee.flow > 0 && clipZ > 1e8) {
        const back = norm3(eye.map((v, i) => v - target[i])), surface = mug.coffeeAt(Math.max(coffee.level, 0)).z;
        const tipZ = machine.clearance;
        gl.useProgram(streamProgram);
        gl.enable(gl.BLEND); gl.depthMask(false);
        gl.uniformMatrix4fv(sp.vp, false, vp); gl.uniform3fv(sp.right, norm3([-back[1], back[0], 0]));
        gl.uniform1f(sp.width, STREAM_MM); gl.uniform1f(sp.time, now / 1000); gl.uniform1f(sp.flow, coffee.flow);
        gl.uniform1f(sp.bottom, tipZ - (tipZ - surface) * coffee.fallen);
        for (const [x, y] of SPOUTS) {
          gl.uniform3f(sp.top, rot[0] * x - rot[1] * y, rot[1] * x + rot[0] * y, tipZ);
          gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        }
        gl.depthMask(true); gl.disable(gl.BLEND);
      }

      if (ringAt && ringAt.alpha > 0) {
        gl.useProgram(flatProgram);
        gl.enable(gl.BLEND);
        gl.uniform1i(f.mode, 1);
        gl.uniform4f(f.place, 0, 0, ringAt.z, ringAt.r);
        gl.uniform4f(f.tint, ...tint.slice(0, 3).map((c) => c * ringAt.alpha * tint[3]), ringAt.alpha * tint[3]);
        gl.bindVertexArray(ring); gl.drawArrays(gl.TRIANGLE_STRIP, 0, ringPts.length / 3);
        gl.disable(gl.BLEND);
      }
    }
    const fading = roomTex && now - sceneAt < SCENE_FADE;
    if (reveal || shading || fading || dragging || steering || glide || view.spin || vel.theta || vel.phi || coffee.at || (mug && coffee.level > 0.01 && !still.matches)) kick(); else last = 0;
  };
  const kick = () => { if (!frame && visible) frame = requestAnimationFrame(draw); };
  let shading = 0; // when the baked shading arrived (it fades in), 0 when settled

  // Sizing, and pausing while the stage is off screen.
  let visible = true;
  new ResizeObserver(() => {
    const dpr = Math.min(devicePixelRatio, 2);
    canvas.width = Math.round(canvas.clientWidth * dpr);
    canvas.height = Math.round(canvas.clientHeight * dpr);
    if (mug) fit();
    kick();
  }).observe(canvas);
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; kick(); }).observe(canvas);

  // Dragging sideways turns the mug on its tray; nothing else moves (no tilt, no zoom). On a
  // phone the view takes every swipe (stage.css touch-action: none), so the page holds still.
  const clampPhi = (p) => Math.min(Math.max(p, PHI[0]), PHI[1]);
  const pointers = new Map();
  let dragging = false;
  canvas.addEventListener("pointerdown", (e) => {
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, [e.clientX, e.clientY]);
    dragging = true; view.spin = 0; vel = { theta: 0, phi: 0 };
    kick();
  });
  canvas.addEventListener("pointermove", (e) => {
    const last = pointers.get(e.pointerId);
    if (!last || reveal) return;
    pointers.set(e.pointerId, [e.clientX, e.clientY]);
    if (pointers.size > 1) return;
    vel = { theta: -(e.clientX - last[0]) * 0.008, phi: 0 };
    view.theta += vel.theta; view.phi = clampPhi(view.phi + vel.phi);
    kick();
  });
  const up = (e) => { pointers.delete(e.pointerId); dragging = pointers.size > 0; kick(); };
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);

  // Far enough that the whole mug fits, whichever way the stage is narrower.
  let size = 80, frameSize = 80; // the mug's largest size; what the view frames (mug and spouts)
  // How much of the view's smaller side the mug fills is the shell's rule for every SeeLab app
  // (web-shell stage.css --frame-share, 0.625); FRAME is that rule where the stylesheet has none.
  const share = parseFloat(getComputedStyle(canvas).getPropertyValue("--frame-share"));
  const framing = share > 0 ? 0.5 / share : FRAME;
  const fit = () => {
    const vfov = (28 * Math.PI) / 180, hfov = 2 * Math.atan(Math.tan(vfov / 2) * canvas.width / Math.max(canvas.height, 1));
    view.dist = (frameSize * framing) / Math.tan(Math.min(vfov, hfov) / 2) + frameSize * 0.5;
  };

  return {
    // mesh: from render-mesh.js; print: the photo to project, { image (an ImageBitmap of the
    // whole photo), edges (print-texture.js edgeColours), camera, profile } (the reading's), or a ready texture { width, height,
    // data } (print-texture.js), or null; undefined keeps the last one.
    // from: { tilt (radians), side (+1 handle right, -1 left) }, where the photo was taken from.
    // The baked shading for the mug on show (built plain), faded in: its light per vertex.
    shade(light) {
      if (!mug) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, mug.buffers.light);
      gl.bufferData(gl.ARRAY_BUFFER, light, gl.STATIC_DRAW);
      shading = performance.now();
      kick();
    },
    // The view as it is now, as a picture (for sharing): drawn once more and taken at once,
    // before the browser clears the canvas.
    snapshot() {
      draw();
      return createImageBitmap(canvas);
    },
    // The photo's print on or off: off shows the model in its glaze colours only.
    setPrint(on) {
      showPrint = on;
      kick();
    },
    // The angle control: x round the machine, y up (negative) or down, each -1 to 1 while
    // held; null when let go (the camera stays where it got to).
    steer(x, y) {
      steering = x === null ? null : { x, y };
      kick();
    },
    // Coffee in the mug or not: poured (rising, then steaming) or drained.
    setCoffee(on) {
      if (on === coffee.on) return;
      coffee.on = on; coffee.from = coffee.level; coffee.at = performance.now();
      kick();
    },
    show(mesh, solid, model, print, from = { tilt: 0.35, side: 1 }, { animate = true } = {}) {
      init();
      shading = 0;
      // A new mug arrives empty, seen straight on, as on a fresh page.
      Object.assign(coffee, { on: false, level: 0, from: 0, at: 0, flow: 0, fallen: 1 });
      view.orbit = 0; glide = 0;
      if (mug) { gl.deleteVertexArray(mug.vao); mug.buffers.forEach((b) => gl.deleteBuffer(b)); gl.deleteTexture(mug.shadowTex); }
      const keep = print === undefined ? mug : (mug?.printTex && gl.deleteTexture(mug.printTex), mug?.edgeTex && gl.deleteTexture(mug.edgeTex), null);
      const { x, y, z } = solid.report.sizeMm;
      const buffers = [];
      mug = {
        vao: vao(gl, mugProgram, { p: [mesh.position, 3], n: [mesh.normal, 3], uv: [mesh.uv, 2], light: [mesh.light, 1], region: [mesh.region, 1] }, buffers),
        buffers, count: mesh.position.length / 3,
        colors: new Float32Array(["outside", "inside", "rim", "handle"].flatMap((r) => hexToLinear(model.surface[r]))),
        shadowTex: texture(gl, mesh.shadow.size, mesh.shadow.size, mesh.shadow.data, gl.R8, gl.RED, false),
        printTex: print?.image ? photoTexture(gl, print.image, aniso) : print ? texture(gl, print.width, print.height, print.data, gl.RGBA8, gl.RGBA, true, aniso) : keep?.printTex ?? null,
        edgeTex: print?.edges ? texture(gl, print.edges.width, print.edges.height, print.edges.data, gl.RGBA8, gl.RGBA, false) : print === undefined ? keep?.edgeTex ?? null : null,
        printMode: print?.image ? 2 : print ? 1 : keep?.printMode ?? 0, projection: print?.image ? print : keep?.projection ?? null,
        extent: mesh.shadow.extent, baseR: radiusAt(model.body.profile, 0) * solid.report.scale, z,
        mouth: (radiusAt(model.body.profile, 1) - model.body.wall) * solid.report.scale, // the opening's inner radius
        // The coffee at a level (0 to 1 of COFFEE of the way up, from just over the floor),
        // filling the mug to its inner wall there.
        coffeeAt(level) {
          const h = COFFEE * (0.12 + 0.88 * level);
          return { z: z * h, r: (radiusAt(model.body.profile, h) - model.body.wall) * solid.report.scale * 0.995 };
        },
        profile: model.body.profile,
      };
      size = Math.max(x, y, z);
      const clearance = clearanceFor(z);
      if (machine?.clearance !== clearance) {
        if (machine) { gl.deleteVertexArray(machine.vao); machine.buffers.forEach((b) => gl.deleteBuffer(b)); }
        const m = machineMesh(z), buffers = [];
        machine = { clearance, buffers, count: m.position.length / 3,
          vao: vao(gl, machineProgram, { p: [m.position, 3], n: [m.normal, 3], uv: [m.uv, 2], material: [m.material, 1], ao: [m.ao, 1] }, buffers) };
      }
      // The mug and the spouts over it in the frame, the rest of the machine running out of it.
      frameSize = Math.max(size, (clearance + 150) * 0.55);
      view.target = [0, 0, Math.max(z * 0.48, (clearance + 60) * 0.42)];
      fit();
      const radius = (h) => radiusAt(model.body.profile, Math.min(Math.max(h / z, 0), 1)) * solid.report.scale;
      const start = { theta: from.side >= 0 ? 0 : Math.PI, phi: SETTLED_PHI };
      // The turn goes the handle's way, so a handle on the left swings into view, not behind.
      // Settled low, as a product photo is taken, so the room shows behind the mug.
      const end = { theta: start.theta + 0.75 * (from.side >= 0 ? 1 : -1), phi: SETTLED_PHI };
      const spin = still.matches ? 0 : 0.00012; // radians per millisecond

      if (!animate || still.matches) {
        reveal = null; clipZ = 1e9; ringAt = null;
        if (animate) Object.assign(view, end);
        view.spin = spin;
        kick();
        return Promise.resolve();
      }
      Object.assign(view, start);
      view.spin = 0;
      vel = { theta: 0, phi: 0 };
      return new Promise((resolve) => {
        const t0 = performance.now(), printMs = 900, turnMs = 1200;
        reveal = (now) => {
          const t = Math.min((now - t0) / printMs, 1), h = ease(t) * (z + 0.5);
          clipZ = h;
          ringAt = { z: h, r: radius(h) + 0.4, alpha: t < 1 ? 1 : Math.max(0, 1 - (now - t0 - printMs) / 300) };
          const e = ease(Math.min(Math.max((now - t0 - printMs * 0.3) / turnMs, 0), 1));
          view.theta = start.theta + (end.theta - start.theta) * e;
          view.phi = start.phi + (end.phi - start.phi) * e;
          if (e >= 1 && t >= 1) { reveal = null; clipZ = 1e9; ringAt = null; view.spin = spin; glide = performance.now(); resolve(); }
        };
        kick();
      });
    },
  };
}

// Compile and link, without waiting for the result (see linked).
function program(gl, vs, fs) {
  const p = gl.createProgram();
  p.shaders = [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]].map(([type, src]) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    gl.attachShader(p, s);
    return s;
  });
  // The same slots in every program, so one vertex array serves the mug's and the sun's pass.
  ["p", "q"].forEach((name, i) => gl.bindAttribLocation(p, i, name));
  gl.linkProgram(p);
  return p;
}

function linked(gl, p) {
  if (gl.getProgramParameter(p, gl.LINK_STATUS)) return;
  throw new Error(p.shaders.map((s) => gl.getShaderInfoLog(s)).join("\n") + gl.getProgramInfoLog(p));
}

function uniforms(gl, p) {
  const out = {};
  for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
    const { name } = gl.getActiveUniform(p, i);
    out[name.replace(/\[0\]$/, "")] = out[name] = gl.getUniformLocation(p, name);
  }
  return out;
}

function vao(gl, p, attributes, buffers = []) {
  const v = gl.createVertexArray();
  gl.bindVertexArray(v);
  for (const [name, [data, size]] of Object.entries(attributes)) {
    const loc = gl.getAttribLocation(p, name);
    if (loc < 0) continue;
    const b = gl.createBuffer();
    buffers.push(b);
    buffers[name] = b;
    gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
  }
  gl.bindVertexArray(null);
  return v;
}

// The photo itself, for the projection: rows from the top, mipmapped (it is seen smaller than
// it is), clamped at the edges.
function photoTexture(gl, image, aniso) {
  const t = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, t);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, image);
  for (const wrap of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, wrap, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.generateMipmap(gl.TEXTURE_2D);
  if (aniso) gl.texParameterf(gl.TEXTURE_2D, aniso.TEXTURE_MAX_ANISOTROPY_EXT, 8);
  return t;
}

// The setting's pictures, mipmapped (the table runs off far and goes out of focus; the glaze
// reflects the room softer): both wrap round the sides, the wood also along (tiles: true).
function sceneTexture(gl, image, tiles) {
  const t = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, t);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, image);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, tiles ? gl.REPEAT : gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.generateMipmap(gl.TEXTURE_2D);
  return t;
}

function texture(gl, w, h, data, internal, format, mips, aniso) {
  const t = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, internal, w, h, 0, format, gl.UNSIGNED_BYTE, data);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, mips ? gl.REPEAT : gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mips ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  if (mips) gl.generateMipmap(gl.TEXTURE_2D);
  if (mips && aniso) gl.texParameterf(gl.TEXTURE_2D, aniso.TEXTURE_MAX_ANISOTROPY_EXT, 8);
  return t;
}

const hexToLinear = (hex) => [1, 3, 5].map((i) => (parseInt(hex.slice(i, i + 2), 16) / 255) ** 2.2);

// An orthographic view, ±reach across, for the sun.
function ortho(reach, near, far) {
  const nf = 1 / (near - far);
  return [1 / reach, 0, 0, 0, 0, 1 / reach, 0, 0, 0, 0, 2 * nf, 0, 0, 0, (far + near) * nf, 1];
}

// A 4×4 matrix's inverse (column-major), for the room's directions.
function invert(m) {
  const a = Array.from(m), inv = new Float32Array(16);
  inv[0] = a[5] * a[10] * a[15] - a[5] * a[11] * a[14] - a[9] * a[6] * a[15] + a[9] * a[7] * a[14] + a[13] * a[6] * a[11] - a[13] * a[7] * a[10];
  inv[4] = -a[4] * a[10] * a[15] + a[4] * a[11] * a[14] + a[8] * a[6] * a[15] - a[8] * a[7] * a[14] - a[12] * a[6] * a[11] + a[12] * a[7] * a[10];
  inv[8] = a[4] * a[9] * a[15] - a[4] * a[11] * a[13] - a[8] * a[5] * a[15] + a[8] * a[7] * a[13] + a[12] * a[5] * a[11] - a[12] * a[7] * a[9];
  inv[12] = -a[4] * a[9] * a[14] + a[4] * a[10] * a[13] + a[8] * a[5] * a[14] - a[8] * a[6] * a[13] - a[12] * a[5] * a[10] + a[12] * a[6] * a[9];
  inv[1] = -a[1] * a[10] * a[15] + a[1] * a[11] * a[14] + a[9] * a[2] * a[15] - a[9] * a[3] * a[14] - a[13] * a[2] * a[11] + a[13] * a[3] * a[10];
  inv[5] = a[0] * a[10] * a[15] - a[0] * a[11] * a[14] - a[8] * a[2] * a[15] + a[8] * a[3] * a[14] + a[12] * a[2] * a[11] - a[12] * a[3] * a[10];
  inv[9] = -a[0] * a[9] * a[15] + a[0] * a[11] * a[13] + a[8] * a[1] * a[15] - a[8] * a[3] * a[13] - a[12] * a[1] * a[11] + a[12] * a[3] * a[9];
  inv[13] = a[0] * a[9] * a[14] - a[0] * a[10] * a[13] - a[8] * a[1] * a[14] + a[8] * a[2] * a[13] + a[12] * a[1] * a[10] - a[12] * a[2] * a[9];
  inv[2] = a[1] * a[6] * a[15] - a[1] * a[7] * a[14] - a[5] * a[2] * a[15] + a[5] * a[3] * a[14] + a[13] * a[2] * a[7] - a[13] * a[3] * a[6];
  inv[6] = -a[0] * a[6] * a[15] + a[0] * a[7] * a[14] + a[4] * a[2] * a[15] - a[4] * a[3] * a[14] - a[12] * a[2] * a[7] + a[12] * a[3] * a[6];
  inv[10] = a[0] * a[5] * a[15] - a[0] * a[7] * a[13] - a[4] * a[1] * a[15] + a[4] * a[3] * a[13] + a[12] * a[1] * a[7] - a[12] * a[3] * a[5];
  inv[14] = -a[0] * a[5] * a[14] + a[0] * a[6] * a[13] + a[4] * a[1] * a[14] - a[4] * a[2] * a[13] - a[12] * a[1] * a[6] + a[12] * a[2] * a[5];
  inv[3] = -a[1] * a[6] * a[11] + a[1] * a[7] * a[10] + a[5] * a[2] * a[11] - a[5] * a[3] * a[10] - a[9] * a[2] * a[7] + a[9] * a[3] * a[6];
  inv[7] = a[0] * a[6] * a[11] - a[0] * a[7] * a[10] - a[4] * a[2] * a[11] + a[4] * a[3] * a[10] + a[8] * a[2] * a[7] - a[8] * a[3] * a[6];
  inv[11] = -a[0] * a[5] * a[11] + a[0] * a[7] * a[9] + a[4] * a[1] * a[11] - a[4] * a[3] * a[9] - a[8] * a[1] * a[7] + a[8] * a[3] * a[5];
  inv[15] = a[0] * a[5] * a[10] - a[0] * a[6] * a[9] - a[4] * a[1] * a[10] + a[4] * a[2] * a[9] + a[8] * a[1] * a[6] - a[8] * a[2] * a[5];
  const det = a[0] * inv[0] + a[1] * inv[4] + a[2] * inv[8] + a[3] * inv[12];
  return inv.map((v) => v / (det || 1));
}

// A depth texture to draw into and compare against (sampler2DShadow, filtered).
function depthTarget(gl, size) {
  const texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, size, size);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_COMPARE_FUNC, gl.LEQUAL);
  const fbo = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, texture, 0);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  return { fbo, texture };
}

function perspective(fovy, aspect, near, far) {
  const f = 1 / Math.tan(fovy / 2), nf = 1 / (near - far);
  return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0];
}

// The light the mug is shaded with comes from over the viewer's left shoulder and turns with
// the view, so whatever side faces you shows the photo's colours as they were (the table's
// soft shadow stays where render-mesh.js cast it, from its LIGHT).
function keyLight(eye, target) {
  const back = norm3(eye.map((v, i) => v - target[i])), right = norm3([-back[1], back[0], 0]);
  return norm3(back.map((v, i) => v + KEY_UP * (i === 2 ? 1 : 0) - KEY_LEFT * right[i]));
}
const KEY_UP = 0.55, KEY_LEFT = 0.45; // how far above and to the left of the view
const norm3 = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); };

function lookAt(eye, target) {
  const sub = (a, b) => a.map((v, i) => v - b[i]), norm = (a) => { const l = Math.hypot(...a); return a.map((v) => v / l); };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const z = norm(sub(eye, target)), x = norm(cross([0, 0, 1], z)), y = cross(z, x);
  return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1];
}

function multiply(a, b) {
  const out = new Float32Array(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) {
    let s = 0;
    for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k];
    out[c * 4 + r] = s;
  }
  return out;
}
