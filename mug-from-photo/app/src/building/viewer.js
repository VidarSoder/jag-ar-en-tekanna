// The mug on a table, drawn with WebGL directly: glazed ceramic under a warm key light and
// a soft studio, baked ambient occlusion, a soft shadow, the photo's print on the outside.
// Each part is shaded for what it is: a clear glaze over the wall and the print, mirroring
// the studio's lights in long, slightly wavering highlights; a lip that catches a line of
// light; an inside with the rim's shadow across it and the far wall in its glaze; a foot
// ring of bare clay; and the narrow dark where the mug meets the table.
// The print is projected from the photo while drawing (the same projection as
// print-texture.js, per pixel), so nothing has to be worked out before the mug appears.
// A new mug "prints" up from the table, seen first from the photo's own angle, then turns
// slowly until you take over. It draws only while something moves. (A general 3D library
// is ~700 KB for what is three small shaders here.)

import { radiusAt } from "../description/mug.js";
import { LIGHT } from "./render-mesh.js";

const MUG_VS = `#version 300 es
in vec3 p;in vec3 n;in vec2 uv;in float light;in float region;
uniform mat4 vp;uniform float aoFade;
out vec3 wp;out vec3 wn;out vec2 tuv;out float ao;flat out int reg;
void main(){wp=p;wn=n;tuv=uv;ao=mix(1.,light,aoFade);reg=int(region+.5);gl_Position=vp*vec4(p,1.);}`;

const MUG_FS = `#version 300 es
precision highp float;
in vec3 wp;in vec3 wn;in vec2 tuv;in float ao;flat in int reg;
uniform vec3 eye,L,colors[4];uniform float clipZ,height,mouth;uniform int printMode;uniform sampler2D print;
uniform float prof[16];uniform vec4 camA,camB;uniform vec2 photoSize;
out vec4 o;
// Lengths in millimetres (height: the mug's; mouth: the opening's inner radius), colours linear.
const vec3 KEY=vec3(1.3,1.22,1.1);                        // the key light, warm, from L (above, front left)
const vec3 SKY=vec3(.6,.64,.7),GROUND=vec3(.3,.27,.24);   // the studio's soft light from above and below
const vec3 TABLE=vec3(.33,.29,.25);                       // the table, as mirrored low in the glaze
const float KEY_PANEL=5.,TOP_LIGHT=3.;                    // the key light's tall softbox and one overhead, as mirrored
const vec2 STRIP=vec2(.96,-.28);const float STRIP_LIGHT=6.; // a strip light to the right, slightly in front
const float F0=.04;                                       // glaze is glass: 4 % mirrored head-on
const float GLOSS_BLUR=.025;                              // how soft its mirror image is: nearly sharp
const float WOBBLE=.03;                                   // how far the glaze's surface leans from the shape
const float WRAP=.12;                                     // light wrapping past the terminator
const float LIP_ROUND=.8;                                 // a flat lip's edges are shaded round over this depth
const float FOOT=1.3;                                     // the bare foot ring's height
const vec3 CLAY=vec3(.46,.4,.33);                         // fired stoneware, unglazed
vec3 lin(vec3 c){return pow(c,vec3(2.2));}
// mug.js's radiusAt: Catmull-Rom through the 16 profile radii.
float radiusAt(float t){
  float x=clamp(t,0.,1.)*15.;int i=min(int(floor(x)),14);float u=x-float(i);
  float p0=prof[max(i-1,0)],p1=prof[i],p2=prof[min(i+1,15)],p3=prof[min(i+2,15)];
  return .5*(2.*p1+(-p0+p2)*u+(2.*p0-5.*p1+4.*p2-p3)*u*u+(-p0+3.*p1-3.*p2+p3)*u*u*u);}
// print-texture.js's projection: the point at this angle and height, through the fitted
// camera (camA: axis, baseY, heightPx, cos tilt; camB: tilt, perspective, facing side, how near), the
// print fading into the glaze near the outline, the back mirrored from the front.
vec3 projected(){
  float a=tuv.x*6.2831853,z=1.-tuv.y;
  float st=sin(camB.x),m=1./(1.-camB.w*(z-.5)*st),m0=1./(1.+camB.w*.5*st);
  float r=radiusAt(z)*camA.z*m,sinHere=sin(camB.x+camB.y*(.5-z));
  float s=max(abs(sin(a)),.35),cosA=(cos(a)>=0.?1.:-1.)*sqrt(1.-s*s);
  float x=camA.x+camB.z*r*cosA,y=camA.y-camA.z*camA.w*((z-.5)*m+.5*m0)+r*s*sinHere;
  if(x<0.||y<0.||x>=photoSize.x-1.||y>=photoSize.y-1.)return colors[0];
  // Towards the outline the photo sees the wall edge-on (shade, the handle's joint, its gap):
  // the print fades into the glaze there instead of being smeared round the side.
  return mix(colors[0],lin(texture(print,vec2(x,y)/photoSize).rgb),smoothstep(.22,.45,abs(sin(a))));}
// Smooth value noise over space, 0..1: the glaze's slow waves and the bare clay's grain.
float hash(vec3 p){p=fract(p*.3183099+.1);p*=17.;return fract(p.x*p.y*p.z*(p.x+p.y+p.z));}
float noise(vec3 x){
  vec3 i=floor(x),f=fract(x);f=f*f*(3.-2.*f);
  return mix(mix(mix(hash(i),hash(i+vec3(1,0,0)),f.x),mix(hash(i+vec3(0,1,0)),hash(i+vec3(1,1,0)),f.x),f.y),
             mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x),mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y),f.z);}
vec3 noise3(vec3 x){return vec3(noise(x),noise(x+7.31),noise(x+13.7))-.5;}
// A fired glaze is not quite the shape under it: it runs and settles in slow waves, longer
// down the wall than round it. It shows only in what the glaze mirrors, so this leans only
// the normal the reflection uses.
vec3 glazeNormal(vec3 N){
  vec3 q=wp*vec3(.12,.12,.05),w=noise3(q);
  return normalize(N+2.*WOBBLE*(w-N*dot(w,N)));}
// A tall light standing round the mug, seen from it in direction dir (a unit vector on the
// table), width its half-width (as a sine), from below the table's edge up to top: the
// lights that draw the long highlights down a glazed wall.
float panel(vec3 r,vec2 dir,float width,float top,float blur){
  vec2 h=r.xy/max(length(r.xy),1e-4);float side=abs(h.x*dir.y-h.y*dir.x);
  return step(0.,dot(h,dir))*(1.-smoothstep(width,width+.02+blur,side))
        *smoothstep(-.85-blur,-.7,r.z)*(1.-smoothstep(top,top+.05+blur,r.z));}
// The studio as the glaze mirrors it (r: a direction; blur: how soft, wider for a rough surface
// or a pixel that spans much of the room): a dim warm room, lighter overhead, the table below
// the horizon, a softbox overhead (the rim's highlight) and two tall panels, a broad one on
// the key light's side and a narrow strip on the right, so a wall seen from above still
// mirrors a light down each side, as in a product photo.
vec3 studio(vec3 r,float blur){
  vec3 c=mix(vec3(.09,.08,.075),vec3(.62,.64,.68),smoothstep(-.1,.9,r.z));
  c=mix(TABLE,c,smoothstep(-blur,blur,r.z+.03));
  c+=TOP_LIGHT*smoothstep(.8,.9+blur,r.z);
  c+=KEY_PANEL*panel(r,normalize(L.xy),.2,.75,blur);
  c+=STRIP_LIGHT*panel(r,STRIP,.05,.6,blur+.015);
  return c;}
// Inside the cup a ray from here either leaves through the mouth or meets the wall across:
// the height where it meets the wall (taken as the mouth's cylinder), above the rim if it gets out.
float wallHit(vec3 d){
  vec2 p=wp.xy;float rc=max(mouth,length(p)+.05),a=dot(d.xy,d.xy),b=dot(p,d.xy),c=dot(p,p)-rc*rc;
  return wp.z+d.z*(-b+sqrt(max(b*b-a*c,0.)))/max(a,1e-5);}
// What the glaze inside mirrors: the studio through the mouth, else the wall across, darker
// the deeper it is; the rim draws the edge between them.
vec3 insideMirror(vec3 r,vec3 base,float blur){
  float z=wallHit(r),free=smoothstep(height-.4,height+.4+blur*20.,z);
  vec3 wall=base*(.03+.55*pow(clamp(z/height,0.,1.),3.));
  return mix(wall,studio(r,blur),free);}
vec3 tone(vec3 c){
  float x=min(c.r,min(c.g,c.b));float f=x<.08?x-6.25*x*x:.04;c-=f;
  float p=max(c.r,max(c.g,c.b));if(p<.76)return c;
  float d=.24;float q=1.-d*d/(p+d-.76);float g=1./(.15*(p-q)+1.);return mix(c*q/p,vec3(q),1.-g);}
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
  // The lip: a flat one's edges are knife-sharp in the mesh; shaded as if rounded, they catch
  // a line of light like a real glazed lip.
  N=normalize(N+vec3(0,0,1.6*smoothstep(height-LIP_ROUND,height,wp.z)*(1.-abs(N.z))));
  // The foot: a ring of bare clay where the glaze was wiped off for the kiln, its edge a little
  // wavy, with the glaze a touch thicker (darker) where it stops.
  float bare=0.;
  if(reg==0&&wp.z<FOOT+2.){
    float edge=FOOT+.5*(noise(vec3(wp.xy*.45,0.))-.5);
    bare=1.-smoothstep(edge-.12,edge+.12,wp.z);
    float bead=smoothstep(edge,edge+.25,wp.z)*(1.-smoothstep(edge+.25,edge+1.2,wp.z));
    vec3 clay=CLAY*mix(.85,1.15,dot(colors[0],vec3(.3,.59,.11)))*(.9+.2*noise(wp*1.7));
    base=mix(base*(1.-.14*bead),clay,bare);}
  // Light: the warm key, wrapped a little round the terminator (fired clay is not quite
  // opaque), and the studio's soft light. Inside the cup the key is cut off by the rim: the
  // rim's shadow falls across the inside, soft as from a softbox, softer the deeper it falls.
  float pen=.6+.3*(height-wp.z),lit=reg==1?smoothstep(height-pen,height+pen,wallHit(L)):1.;
  float wrap=max((dot(N,L)+WRAP)/(1.+WRAP),0.);
  vec3 hemi=mix(GROUND,SKY,N.z*.5+.5);
  vec3 diff=base*(KEY*wrap*lit*(reg==1?mix(.55,1.,ao):ao)+hemi*ao);
  // The glaze over it all (the print sits under it): a near mirror of the studio, its share
  // growing towards the edges (Fresnel). Bare clay reflects almost nothing.
  vec3 G=glazeNormal(N),R=reflect(-V,G);
  float F=(F0+(1.-F0)*pow(1.-max(dot(G,V),0.),5.))*(1.-.92*bare);
  float blur=GLOSS_BLUR+bare*.5+length(fwidth(R))*.6;
  vec3 spec=(reg==1?insideMirror(R,base,blur):studio(R,blur))*F*mix(.35,1.,ao);
  o=vec4(pow(tone(diff*(1.-F)+spec),vec3(1./2.2)),1.);}`;

// The table (its shadow and the contact under the base) and the printing ring.
const FLAT_VS = `#version 300 es
in vec3 q;uniform mat4 vp;uniform vec4 place;out vec2 g;
void main(){g=q.xy;gl_Position=vp*vec4(q.xy*(place.w+q.z)+place.xy,place.z,1.);}`;

const FLAT_FS = `#version 300 es
precision highp float;
in vec2 g;uniform int mode;uniform sampler2D shadow;uniform float baseR,extent;uniform vec4 tint;out vec4 o;
void main(){
  if(mode==1){o=tint;return;}
  float r=length(g)*extent;
  // The cast shadow, the soft dark under the base, and a narrow crease where the foot meets
  // the table (what makes a mug sit on it rather than float).
  float a=texture(shadow,g*.5+.5).r*.2+.32*(1.-smoothstep(baseR*.55,baseR*1.2,r))+.22*(1.-smoothstep(baseR*.97,baseR*1.05,r));
  a*=1.-smoothstep(.75,1.,length(g));
  o=vec4(0.,0.,0.,a);}`;

const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
const still = matchMedia("(prefers-reduced-motion: reduce)");

export function createViewer(canvas, { tint = [0.07, 0.07, 0.07, 0.9] } = {}) {
  const gl = canvas.getContext("webgl2", { antialias: true, premultipliedAlpha: true, preserveDrawingBuffer: false });
  if (!gl) throw new Error("WebGL 2 saknas");
  // Shaders compile in the background (KHR_parallel_shader_compile): nothing asks for the
  // result until the first mug is shown, so creating the viewer early never blocks the page.
  gl.getExtension("KHR_parallel_shader_compile");
  const mugProgram = program(gl, MUG_VS, MUG_FS), flatProgram = program(gl, FLAT_VS, FLAT_FS);
  let u = null, f = null, quad = null, ring = null;
  const ringPts = [];
  for (let i = 0; i <= 96; i++) { const a = (i / 96) * 2 * Math.PI; ringPts.push(Math.cos(a), Math.sin(a), 0, Math.cos(a), Math.sin(a), 1); }
  const init = () => {
    if (u) return;
    linked(gl, mugProgram); linked(gl, flatProgram);
    u = uniforms(gl, mugProgram); f = uniforms(gl, flatProgram);
    // Unit shapes: a quad for the table, a ring (inner and outer edge) for printing.
    quad = vao(gl, flatProgram, { q: [new Float32Array([-1, -1, 0, 1, -1, 0, -1, 1, 0, 1, 1, 0]), 3] });
    ring = vao(gl, flatProgram, { q: [new Float32Array(ringPts), 3] });
  };
  gl.enable(gl.DEPTH_TEST);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  const aniso = gl.getExtension("EXT_texture_filter_anisotropic");

  let mug = null;            // { vao, count, colors, shadowTex, printTex, baseR, extent, z, radius(h) }
  let showPrint = true;      // the photo's print on the mug, or its glaze colours only (setPrint)
  let clipZ = 1e9, ringAt = null;
  const view = { theta: 0, phi: 0.4, dist: 300, target: [0, 0, 30], min: 80, max: 900, spin: 0 };
  let vel = { theta: 0, phi: 0 }, reveal = null, frame = 0, last = 0;

  const draw = () => {
    frame = 0;
    const now = performance.now(), dt = Math.min(now - (last || now), 50);
    last = now;
    if (reveal) reveal(now);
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
      const eye = [target[0] + dist * Math.sin(theta) * Math.cos(phi), target[1] - dist * Math.cos(theta) * Math.cos(phi), target[2] + dist * Math.sin(phi)];
      const vp = multiply(perspective((28 * Math.PI) / 180, w / Math.max(h, 1), dist * 0.1, dist * 4), lookAt(eye, target));

      gl.useProgram(flatProgram);
      gl.uniformMatrix4fv(f.vp, false, vp);
      gl.disable(gl.DEPTH_TEST); gl.enable(gl.BLEND);
      gl.uniform1i(f.mode, 0);
      gl.uniform4f(f.place, 0, 0, 0, mug.extent);
      gl.uniform1f(f.extent, mug.extent); gl.uniform1f(f.baseR, mug.baseR);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, mug.shadowTex); gl.uniform1i(f.shadow, 1);
      gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.enable(gl.DEPTH_TEST); gl.disable(gl.BLEND);

      gl.useProgram(mugProgram);
      gl.uniformMatrix4fv(u.vp, false, vp);
      const fade = shading ? Math.min((performance.now() - shading) / 450, 1) : 1;
      if (fade >= 1) shading = 0;
      gl.uniform1f(u.aoFade, fade);
      gl.uniform3fv(u.eye, eye); gl.uniform3fv(u.L, LIGHT); gl.uniform3fv(u["colors[0]"], mug.colors);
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
      gl.bindVertexArray(mug.vao); gl.drawArrays(gl.TRIANGLES, 0, mug.count);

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
    if (reveal || shading || dragging || view.spin || vel.theta || vel.phi) kick(); else last = 0;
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

  // Orbit: drag to turn, wheel or pinch to zoom.
  const clampPhi = (p) => Math.min(Math.max(p, 0.03), 1.45);
  const pointers = new Map();
  let dragging = false, pinch = 0;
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
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (pinch) zoom(pinch / d);
      pinch = d;
      return;
    }
    vel = { theta: -(e.clientX - last[0]) * 0.008, phi: (e.clientY - last[1]) * 0.008 };
    view.theta += vel.theta; view.phi = clampPhi(view.phi + vel.phi);
    kick();
  });
  const up = (e) => { pointers.delete(e.pointerId); pinch = 0; dragging = pointers.size > 0; kick(); };
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);
  canvas.addEventListener("wheel", (e) => { e.preventDefault(); zoom(Math.exp(e.deltaY * 0.001)); }, { passive: false });
  const zoom = (k) => { view.dist = Math.min(Math.max(view.dist * k, view.min), view.max); view.spin = 0; kick(); };

  // Far enough that the whole mug fits, whichever way the stage is narrower.
  let size = 80;
  const fit = () => {
    const vfov = (28 * Math.PI) / 180, hfov = 2 * Math.atan(Math.tan(vfov / 2) * canvas.width / Math.max(canvas.height, 1));
    view.dist = (size * 0.62) / Math.tan(Math.min(vfov, hfov) / 2) + size * 0.5;
    view.min = view.dist * 0.4; view.max = view.dist * 3;
  };

  return {
    // mesh: from render-mesh.js; print: the photo to project, { image (an ImageBitmap of the
    // whole photo), camera, profile } (the reading's), or a ready texture { width, height,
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
    // The photo's print on or off: off shows the model in its glaze colours only.
    setPrint(on) {
      showPrint = on;
      kick();
    },
    show(mesh, solid, model, print, from = { tilt: 0.35, side: 1 }, { animate = true } = {}) {
      init();
      shading = 0;
      if (mug) { gl.deleteVertexArray(mug.vao); mug.buffers.forEach((b) => gl.deleteBuffer(b)); gl.deleteTexture(mug.shadowTex); }
      const keep = print === undefined ? mug : (mug?.printTex && gl.deleteTexture(mug.printTex), null);
      const { x, y, z } = solid.report.sizeMm;
      const buffers = [];
      mug = {
        vao: vao(gl, mugProgram, { p: [mesh.position, 3], n: [mesh.normal, 3], uv: [mesh.uv, 2], light: [mesh.light, 1], region: [mesh.region, 1] }, buffers),
        buffers, count: mesh.position.length / 3,
        colors: new Float32Array(["outside", "inside", "rim", "handle"].flatMap((r) => hexToLinear(model.surface[r]))),
        shadowTex: texture(gl, mesh.shadow.size, mesh.shadow.size, mesh.shadow.data, gl.R8, gl.RED, false),
        printTex: print?.image ? photoTexture(gl, print.image, aniso) : print ? texture(gl, print.width, print.height, print.data, gl.RGBA8, gl.RGBA, true, aniso) : keep?.printTex ?? null,
        printMode: print?.image ? 2 : print ? 1 : keep?.printMode ?? 0, projection: print?.image ? print : keep?.projection ?? null,
        extent: mesh.shadow.extent, baseR: radiusAt(model.body.profile, 0) * solid.report.scale, z,
        mouth: (radiusAt(model.body.profile, 1) - model.body.wall) * solid.report.scale, // the opening's inner radius
        profile: model.body.profile,
      };
      size = Math.max(x, y, z);
      view.target = [0, 0, z * 0.48];
      fit();
      const radius = (h) => radiusAt(model.body.profile, Math.min(Math.max(h / z, 0), 1)) * solid.report.scale;
      const start = { theta: from.side >= 0 ? 0 : Math.PI, phi: from.tilt };
      // The turn goes the handle's way, so a handle on the left swings into view, not behind.
      const end = { theta: start.theta + 0.75 * (from.side >= 0 ? 1 : -1), phi: 0.42 };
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
          if (e >= 1 && t >= 1) { reveal = null; clipZ = 1e9; ringAt = null; view.spin = spin; resolve(); }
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

function perspective(fovy, aspect, near, far) {
  const f = 1 / Math.tan(fovy / 2), nf = 1 / (near - far);
  return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0];
}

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
