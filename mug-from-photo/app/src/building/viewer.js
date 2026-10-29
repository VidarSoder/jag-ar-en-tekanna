// The mug on a table, drawn with WebGL directly: a calm, satin ceramic in one soft light,
// baked ambient occlusion, a soft shadow, the photo's print on the outside. The print and the
// colours read from the photo carry the look; the shading stays quiet under them.
// The print is projected from the photo while drawing (the same projection as
// print-texture.js, per pixel), so nothing has to be worked out before the mug appears.
// A new mug "prints" up from the table, seen first from the photo's own angle, then turns
// slowly until you take over. It draws only while something moves. (A general 3D library
// is ~700 KB for what is three small shaders here.)

import { radiusAt } from "../description/mug.js";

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
// Lengths in millimetres (height: the mug's; mouth: the opening's inner radius), colours linear.
// A calm, satin ceramic: the photo's print and colours are the look, and the light only says
// where the form turns. The light (L) comes from just over the viewer's shoulder, so the side
// facing you comes out much as it was read, and the form shows towards the edges.
const vec3 LIT=vec3(1.05,1.04,1.02);                       // the side towards the light, barely warm
const vec3 SHADE=vec3(.55,.56,.6);                         // the side away from it, a touch cooler, never dark
const float WRAP=.7;                                       // how far the light wraps round: broad, soft shading
const float SHEEN=.03;                                     // a satin glaze's faint, broad sheen
const float FALLOFF=.8;                                    // how dim the outside gets where it turns edge-on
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
  float w=smoothstep(.3,.55,s)*(all(greaterThanEqual(p,vec2(0)))&&all(lessThan(p,vec2(1)))?1.:0.);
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
  // A satin glaze: a faint, broad sheen towards the light, nothing that sits on the print.
  c+=SHEEN*pow(max(dot(N,normalize(L+V)),0.),12.)*occ;
  o=vec4(pow(tone(c),vec3(1./2.2)),1.);}`;

// The table (a soft pool of light the mug stands in, its shadow and the contact under the base)
// and the printing ring.
const FLAT_VS = `#version 300 es
in vec3 q;uniform mat4 vp;uniform vec4 place;out vec2 g;
void main(){g=q.xy;gl_Position=vp*vec4(q.xy*(place.w+q.z)+place.xy,place.z,1.);}`;

const FLAT_FS = `#version 300 es
precision highp float;
in vec2 g;uniform int mode;uniform sampler2D shadow;uniform float baseR,extent;uniform vec4 tint,pool;uniform vec3 wood;uniform vec2 screen;uniform float poolR;out vec4 o;
void main(){
  if(mode==1){o=tint;return;}
  // The table: light oak with a fine grain (in millimetres, so it turns with the mug), lit
  // brightest where the mug stands and running off into the backdrop with no edge to see, as a
  // product photo's set; it also fades before any edge of the canvas (premultiplied).
  if(mode==2){
    vec2 w=g*poolR;float r=length(g);
    // Grain: a few waves across the boards, bent by slow ones along them; each fades out where it
    // gets finer than about two pixels (fwidth), so far off the wood goes plain rather than stripy.
    float px=fwidth(w.x),u=w.x+3.*sin(w.y*.031)+1.2*sin(w.y*.11+w.x*.02);
    float grain=.018*sin(u*.9)*(1.-smoothstep(.8,2.,px*.9))+.011*sin(u*2.6+sin(w.y*.07))*(1.-smoothstep(.8,2.,px*2.6))+.006*sin(u*6.1)*(1.-smoothstep(.8,2.,px*6.1));
    vec3 c=mix(pool.rgb,wood,smoothstep(.05,.6,r))*(1.+grain);
    vec2 e=gl_FragCoord.xy/screen;float edge=smoothstep(0.,.18,min(min(e.x,1.-e.x),min(e.y,1.-e.y)));
    float a=pool.a*edge*(1.-smoothstep(.5,1.,r));o=vec4(c*a,a);return;}
  float r=length(g)*extent;
  float a=texture(shadow,g*.5+.5).r*.2+.32*(1.-smoothstep(baseR*.55,baseR*1.2,r));
  a*=1.-smoothstep(.75,1.,length(g));
  o=vec4(0.,0.,0.,a);}`;

const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
// Staged like a product photo: the mug a little smaller in the frame (FRAME: half the view's
// height as a share of the mug's size), on a light oak table POOL times its shadow's reach
// across (WOOD, sRGB; lighter where the mug stands), that runs off into the backdrop the page
// draws behind the canvas.
const FRAME = 0.8, POOL = 2.2, WOOD = [0.86, 0.77, 0.64];
const still = matchMedia("(prefers-reduced-motion: reduce)");

export function createViewer(canvas, { tint = [0.07, 0.07, 0.07, 0.9] } = {}) {
  // The pool's colour: the stage's lit centre (style.css --stage-hi), at most this opaque.
  const hi = getComputedStyle(canvas).getPropertyValue("--stage-hi").trim() || "#fffaf2";
  const pool = [...hexToSrgb(hi), 1];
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

  let mug = null;            // { vao, count, colors, shadowTex, printTex, edgeTex, baseR, extent, z, radius(h) }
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
      gl.uniform1i(f.mode, 2);
      gl.uniform4f(f.place, 0, 0, 0, mug.extent * POOL);
      gl.uniform4f(f.pool, ...pool); gl.uniform3f(f.wood, ...WOOD); gl.uniform2f(f.screen, w, h); gl.uniform1f(f.poolR, mug.extent * POOL);
      gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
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
      gl.uniform3fv(u.eye, eye); gl.uniform3fv(u.L, keyLight(eye, target)); gl.uniform3fv(u["colors[0]"], mug.colors);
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
    view.dist = (size * FRAME) / Math.tan(Math.min(vfov, hfov) / 2) + size * 0.5;
    view.min = view.dist * 0.4; view.max = view.dist * 3;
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
    show(mesh, solid, model, print, from = { tilt: 0.35, side: 1 }, { animate = true } = {}) {
      init();
      shading = 0;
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

const hexToSrgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
const hexToLinear = (hex) => [1, 3, 5].map((i) => (parseInt(hex.slice(i, i + 2), 16) / 255) ** 2.2);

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
