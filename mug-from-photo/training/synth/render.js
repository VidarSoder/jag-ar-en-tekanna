// Draw a synthetic scene (scene.js) with WebGL: a photo behind, the mug in the middle built
// by the app's own builder (so it is a real mug/1 solid, with baked occlusion), things
// around it and in front, soft shadows under them. From seed 70000 a real surface under them
// (a table running off into the photo) and a real room's light: glossy glazes reflect it,
// and sometimes it is the backdrop too (make-assets.py). A second pass draws only "is it the
// middle mug" into an exact mask: the visible pixels of that mug and nothing else.

import Manifold from "../../app/vendor/manifold-3d@3.5.4/manifold.js";
import { buildSolid } from "../../app/src/building/solid.js";
import { bakeOcclusion } from "../../app/src/building/occlusion.js";
import { renderMesh } from "../../app/src/building/render-mesh.js";
import { radiusAt } from "../../app/src/description/mug.js";
import { randomMug, randomScene, rng } from "./scene.js";
import { cameraOf, identity, normalize, place } from "./camera.js";

const LIT_VS = `#version 300 es
in vec3 p;in vec3 n;in vec2 uv;in float light;in float region;
uniform mat4 vp,model;
out vec3 wp;out vec3 wn;out vec2 tuv;out float ao;flat out int reg;
void main(){vec4 w=model*vec4(p,1.);wp=w.xyz;wn=mat3(model)*n;tuv=uv;ao=light;reg=int(region+.5);gl_Position=vp*w;}`;

const LIT_FS = `#version 300 es
precision highp float;precision highp int;
in vec3 wp;in vec3 wn;in vec2 tuv;in float ao;flat in int reg;
uniform vec3 eye,L,lightColour,colors[4];uniform float ambient,gloss;uniform int mode;uniform sampler2D tex;
uniform sampler2D room;uniform int hasRoom;uniform float roomYaw,roomGain;
out vec4 o;
vec3 lin(vec3 c){return pow(c,vec3(2.2));}
// The room panorama (equirectangular, uploaded upside down) in a direction, blurred by lod.
vec3 roomAt(vec3 d,float lod){
  vec2 uv=vec2(fract(atan(d.y,d.x)/6.2831853+.5+roomYaw),1.-acos(clamp(d.z,-1.,1.))/3.14159265);
  return lin(textureLod(room,uv,lod).rgb)*roomGain;}
void main(){
  // The mask pass: the handle red, what is seen through the rim yellow (the inner wall, and the
  // rim band's inward face: the mug stands on its axis at the origin, so inward is a normal
  // toward it), the rest white; mode 3 is the drink in the cup, yellow too.
  if(mode==1){bool inner=reg==1||(reg==2&&dot(wn.xy,wp.xy)<0.);o=reg==3?vec4(1.,0.,0.,1.):inner?vec4(1.,1.,0.,1.):vec4(1.);return;}
  if(mode==3){o=vec4(1.,1.,0.,1.);return;}
  if(mode==2){o=vec4(0.,0.,0.,1.);return;}
  vec3 base=reg==0?lin(texture(tex,tuv).rgb):colors[reg];
  vec3 N=normalize(wn);if(!gl_FrontFacing)N=-N;
  vec3 V=normalize(eye-wp),H=normalize(L+V);
  float nl=max(dot(N,L),0.),F=.04+.96*pow(1.-max(dot(N,V),0.),5.);
  vec3 hemi=mix(vec3(.3,.27,.24),vec3(.62,.66,.72),N.z*.5+.5)*ambient;
  vec3 r=reflect(-V,N);
  vec3 env=mix(vec3(.16,.15,.14),vec3(.95,.96,1.),smoothstep(-.35,.85,r.z))*.5+3.*smoothstep(.93,.97,dot(r,L));
  if(hasRoom==1){hemi=roomAt(N,7.)*ambient*1.6;env=roomAt(r,mix(4.,.5,gloss))*1.4+2.*smoothstep(.95,.98,dot(r,L));}
  vec3 c=base*(lightColour*nl+hemi)*ao*(1.-F*gloss)+(env*F+lightColour*pow(max(dot(N,H),0.),200.)*nl)*gloss*mix(.3,1.,ao);
  o=vec4(pow(c/(1.+c*.25),vec3(1./2.2)),1.);}`;

const FLAT_VS = `#version 300 es
in vec2 q;uniform mat4 vp;uniform vec4 place;uniform int screen;out vec2 g;out vec2 wxy;
void main(){g=q;wxy=q*place.w+place.xy;gl_Position=screen>=1&&screen!=3?vec4(q,0.,1.):vp*vec4(wxy,place.z,1.);}`;

const FLAT_FS = `#version 300 es
precision highp float;precision highp int;
in vec2 g;in vec2 wxy;uniform int screen;uniform sampler2D tex;uniform vec4 crop;uniform float blur,shadow;out vec4 o;
uniform vec4 table;uniform vec3 tableLight;uniform mat4 inv;uniform vec3 eyeAt;uniform float roomYaw,roomGain;
void main(){
  // The table: a surface photo repeated every table.x (turned by table.y, shifted by table.zw),
  // lit like the objects, fading out before the quad's edge into the photo behind.
  if(screen==3){
    float c=cos(table.y),s=sin(table.y);vec2 t=mat2(c,s,-s,c)*wxy/table.x+table.zw;
    vec3 col=texture(tex,t).rgb*tableLight;
    float a=1.-smoothstep(.45,1.,length(g));o=vec4(col,a);return;}
  // The room as the backdrop: the panorama in the direction each pixel looks, blurred.
  if(screen==4){
    vec4 f=inv*vec4(g,1.,1.);vec3 d=normalize(f.xyz/f.w-eyeAt);
    vec2 uv=vec2(fract(atan(d.y,d.x)/6.2831853+.5+roomYaw),1.-acos(clamp(d.z,-1.,1.))/3.14159265);
    o=vec4(textureLod(tex,uv,blur).rgb*min(roomGain,1.15),1.);return;}
  if(screen==1){o=vec4(texture(tex,crop.xy+(g*.5+.5)*crop.zw,blur).rgb,1.);return;}
  if(screen==2){vec4 t=texture(tex,g*.5+.5);o=vec4(t.rgb,t.a*shadow);return;}
  float a=shadow*(1.-smoothstep(.3,1.,length(g)));o=vec4(0.,0.,0.,a);}`;

// photos: [{ bitmap, background, texture(gl) }]: the mug photos for printed motifs, the
// background ones (no mugs in them) behind.
export async function createRenderer(canvas, photos) {
  const backgrounds = photos.filter((p) => p.background), prints = photos.filter((p) => !p.background && !p.kind);
  const tables = photos.filter((p) => p.kind === "table"), rooms = photos.filter((p) => p.kind === "room");
  const gl = canvas.getContext("webgl2", { antialias: true, preserveDrawingBuffer: true, premultipliedAlpha: false });
  const lit = program(gl, LIT_VS, LIT_FS), flat = program(gl, FLAT_VS, FLAT_FS);
  const u = uniforms(gl, lit), f = uniforms(gl, flat);
  const wasm = await Manifold(); wasm.setup();
  const quad = vao(gl, flat, { q: [new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), 2] });
  const meshes = new Map(); // mug seed -> { vao, count, mug, H, radius }
  const idTarget = gl.createFramebuffer(), idColour = gl.createRenderbuffer(), idDepth = gl.createRenderbuffer();
  const offTarget = gl.createFramebuffer(), offDepth = gl.createRenderbuffer(); // shadows and reflections, drawn aside

  const mugMesh = (seed, version = 1, bank = null, warp = null) => {
    const key = `${seed}:${version}:${bank}:${JSON.stringify(warp)}`;
    if (meshes.has(key)) return meshes.get(key);
    const mug = randomMug(rng(seed), version, bank, warp);
    const solid = buildSolid(wasm, mug, { longestMm: 80 });
    const mesh = renderMesh({ ...solid, ao: bakeOcclusion(solid.positions, solid.indices, solid.shape, () => {}) });
    const entry = { vao: vao(gl, lit, { p: [mesh.position, 3], n: [mesh.normal, 3], uv: [mesh.uv, 2], light: [mesh.light, 1], region: [mesh.region, 1] }),
      count: mesh.position.length / 3, mug, H: solid.report.sizeMm.z, radius: Math.max(solid.report.sizeMm.x, solid.report.sizeMm.y) / 2 };
    meshes.set(key, entry);
    if (meshes.size > 80) { const [old] = meshes.keys(); gl.deleteVertexArray(meshes.get(old).vao); meshes.delete(old); }
    return entry;
  };
  const shapes = new Map(); // kind -> geometry, made once
  const shape = (kind) => shapes.get(kind) ?? shapes.set(kind, makeShape(gl, lit, kind)).get(kind);

  return function render(seed, size) {
    const scene = randomScene(seed), r = rng(seed ^ 0x5bd1e995);
    canvas.width = canvas.height = size;
    const target = mugMesh(scene.mug.seed, scene.mug.version, scene.mug.bank ?? null, scene.mug.warp ?? null), H = target.H;
    const { camera: c, light } = scene;
    const { eye, vp } = cameraOf(c, H, target.radius);
    const L = normalize([Math.cos(light.azimuth) * Math.cos(light.elevation), Math.sin(light.azimuth) * Math.cos(light.elevation), Math.sin(light.elevation)]);
    const lightColour = [1 + light.warmth, 1, 1 - light.warmth].map((v) => v * light.strength);

    // What to draw: the middle mug, then the things around and in front.
    const surface = scene.mug.pale ? { outside: scene.mug.pale, inside: scene.mug.pale, rim: scene.mug.pale, handle: scene.mug.pale } : { ...target.mug.surface };
    if (scene.mug.handleColour) surface.handle = scene.mug.handleColour; // (scene.js, from seed 60000)
    const draws = [{ geometry: target, model: identity(), colors: surface, decoration: scene.mug.decoration, target: true, footprint: target.radius }];
    const toCamera = normalize([eye[0], eye[1], 0]), across = [-toCamera[1], toCamera[0], 0];
    for (const t of scene.things) {
      const at = t.front ? [toCamera[0] * t.near * H * 1.4 + across[0] * t.along * H, toCamera[1] * t.near * H * 1.4 + across[1] * t.along * H] : [t.at[0] * H, t.at[1] * H];
      if (t.kind === "mug") {
        const other = mugMesh(t.seed, scene.mug.version);
        const s = (t.size * H) / other.H;
        draws.push({ geometry: other, model: place(at, s, t.turn), colors: other.mug.surface, decoration: t.decoration, footprint: other.radius * s });
      } else {
        const g = shape(t.kind), s = t.size * H;
        draws.push({ geometry: g, model: place(at, s, t.turn), colors: { outside: t.decoration.colours[0], inside: t.decoration.colours[1], rim: t.decoration.colours[1], handle: t.decoration.colours[2] }, decoration: t.decoration, footprint: g.radius * s });
      }
    }

    // Saucer, coffee, hand (scene.js, from seed 36000). The mug/1 handle points along +x.
    const plain = (c, glossy = 0.8) => ({ kind: "plain", colours: [c, c, c], count: 1, angle: 0, photo: 0, crop: [0, 0, 1], glossy });
    const solidOf = (c) => ({ outside: c, inside: c, rim: c, handle: c });
    const tr = (m, x, y, z) => { m[12] += x; m[13] += y; m[14] += z; return m; };
    // A shape turned about its height (z), laid down to point along angle a on the table, at (x, y, z).
    const lay = (s, a, x, y, z) => new Float32Array([0, 0, -s, 0, -s * Math.sin(a), s * Math.cos(a), 0, 0, s * Math.cos(a), s * Math.sin(a), 0, 0, x, y, z, 1]);
    const mugR = target.radius;
    if (scene.saucer) {
      const s = scene.saucer.size * mugR;
      draws.push({ geometry: shape("saucer"), model: tr(place([0, 0], s, 0), 0, 0, -0.012 * H), colors: solidOf(scene.saucer.colour), decoration: plain(scene.saucer.colour, scene.saucer.glossy), footprint: s * 0.6 });
    }
    if (scene.liquid) {
      const m = target.mug, z = scene.liquid.level;
      const r = (radiusAt(m.body.profile, z) - m.body.wall * 1.1) * H;
      if (r > 0) draws.push({ geometry: shape("disc"), model: tr(place([0, 0], r, 0), 0, 0, z * H), colors: solidOf(scene.liquid.colour), decoration: plain(scene.liquid.colour, 0.9), target: true, opening: true, footprint: 0 });
    }
    if (scene.hand && target.mug.handle) {
      const h = scene.hand, path = target.mug.handle.path, k = H; // the path is in mug heights
      const reach = Math.max(...path.map(([o]) => o)), zs = path.map(([, z]) => z);
      const top = Math.max(...zs), bottom = Math.min(...zs), out = radiusAt(target.mug.body.profile, (top + bottom) / 2) * k;
      const skin = solidOf(h.skin), deco = plain(h.skin, 0.25), finger = shape("finger");
      for (let f = 0; f < h.fingers; f++) {
        const z = (bottom + (top - bottom) * (0.25 + (0.5 * (f + 0.5)) / h.fingers)) * k;
        // a finger along y, through the handle's loop
        draws.push({ geometry: finger, model: lay(0.15 * k, Math.PI / 2, out + reach * k * h.grip, -0.22 * k, z), colors: skin, decoration: deco, footprint: 0 });
      }
      draws.push({ geometry: finger, model: lay(0.15 * k, 0.3, out + reach * k * 0.3, 0.02 * k, top * k + 0.08 * k), colors: skin, decoration: deco, footprint: 0 });
      const palm = place([0, 0], 0.9 * k, h.arm * 0.3);
      draws.push({ geometry: shape("palm"), model: tr(palm, out + reach * k + 0.15 * k, 0.1 * k, ((top + bottom) / 2 - 0.35) * k), colors: skin, decoration: deco, footprint: 0 });
      draws.push({ geometry: shape("arm"), model: lay(1.4 * k, h.arm, out + reach * k + 0.25 * k, 0.1 * k, ((top + bottom) / 2 - 0.05) * k), colors: skin, decoration: deco, footprint: 0 });
    }

    gl.viewport(0, 0, size, size);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.clearColor(0, 0, 0, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    // The photo behind, a crop of one of the real photos (away from its mug), or a gradient.
    gl.disable(gl.DEPTH_TEST);
    gl.useProgram(flat);
    const bg = background(gl, scene.background, backgrounds, r);
    gl.uniform1i(f.screen, 1);
    gl.uniform4f(f.crop, ...bg.crop);
    gl.uniform1f(f.blur, scene.background.blur);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, bg.texture); gl.uniform1i(f.tex, 0);
    gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    const room = scene.room && rooms.length ? rooms[Math.floor(scene.room.i * rooms.length)] : null;
    if (room && scene.roomBackdrop) {
      gl.uniform1i(f.screen, 4);
      gl.uniformMatrix4fv(f.inv, false, invert(vp)); gl.uniform3fv(f.eyeAt, eye);
      gl.uniform1f(f.roomYaw, scene.room.yaw); gl.uniform1f(f.roomGain, scene.room.gain); gl.uniform1f(f.blur, scene.roomBackdrop.blur);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, room.texture(gl)); gl.uniform1i(f.tex, 0);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    if (scene.table && tables.length) {
      const t = scene.table, tex = tables[Math.floor(t.i * tables.length)].texture(gl);
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.uniform1i(f.screen, 3);
      gl.uniformMatrix4fv(f.vp, false, vp);
      gl.uniform4f(f.place, 0, 0, 0, 16 * H);
      gl.uniform4f(f.table, t.scale * H, t.turn, t.shift[0], t.shift[1]);
      const lift = light.ambient * 0.9 + light.strength * Math.max(L[2], 0) * 0.6;
      gl.uniform3fv(f.tableLight, lightColour.map((v) => (v / Math.max(light.strength, 0.01)) * lift * t.tint));
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(f.tex, 0);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.disable(gl.BLEND);
    }
    // Soft shadows on the table under everything, offset away from the light.
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.uniform1i(f.screen, 0);
    gl.uniformMatrix4fv(f.vp, false, vp);
    gl.uniform1f(f.shadow, light.shadow + 0.15);
    for (const d of draws) {
      const off = 0.35 * d.footprint / Math.tan(light.elevation);
      gl.uniform4f(f.place, d.model[12] - L[0] * off, d.model[13] - L[1] * off, 0.05, d.footprint * 1.35);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    gl.disable(gl.BLEND);
    // The objects, lit.
    gl.useProgram(lit);
    gl.uniformMatrix4fv(u.vp, false, vp);
    gl.uniform3fv(u.eye, eye); gl.uniform3fv(u.L, L); gl.uniform3fv(u.lightColour, lightColour);
    gl.uniform1f(u.ambient, light.ambient);
    gl.uniform1i(u.hasRoom, room ? 1 : 0);
    if (room) {
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, room.texture(gl)); gl.uniform1i(u.room, 1);
      gl.uniform1f(u.roomYaw, scene.room.yaw); gl.uniform1f(u.roomGain, scene.room.gain);
      gl.activeTexture(gl.TEXTURE0);
    }
    const textures = draws.map((d) => decorationTexture(gl, d.decoration, d.colors.outside, prints));
    const drawAll = (list, mode, mirror = false) => {
      gl.uniform1i(u.mode, mode);
      list.forEach((d, i) => {
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, textures[draws.indexOf(d)] ?? textures[i]); gl.uniform1i(u.tex, 0);
        gl.uniform3fv(u["colors[0]"], ["outside", "inside", "rim", "handle"].flatMap((k) => linear(d.colors[k])));
        gl.uniform1f(u.gloss, d.decoration.glossy);
        gl.uniformMatrix4fv(u.model, false, mirror ? mirrored(d.model) : d.model);
        gl.bindVertexArray(d.geometry.vao); gl.drawArrays(gl.TRIANGLES, 0, d.count ?? d.geometry.count);
      });
    };
    // Not the mug, though it touches it (scene.js, from seed 32000): its shadow on a wall behind,
    // and its reflection in a glossy table. Each is drawn aside, then laid over the photo once,
    // half see-through, before the objects cover it; the mask pass never sees them.
    const aside = (draw, fade) => {
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, size, size, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.bindFramebuffer(gl.FRAMEBUFFER, offTarget);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
      gl.bindRenderbuffer(gl.RENDERBUFFER, offDepth); gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, size, size);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, offDepth);
      gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      draw();
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.disable(gl.DEPTH_TEST);
      gl.useProgram(flat);
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.uniform1i(f.screen, 2); gl.uniform1f(f.shadow, fade);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(f.tex, 0);
      gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.disable(gl.BLEND);
      gl.deleteTexture(tex);
      gl.useProgram(lit);
    };
    if (scene.wallShadow) {
      const w = scene.wallShadow, m = Float32Array.from(draws[0].model);
      for (const k of [0, 1, 2, 4, 5, 6, 8, 9, 10]) m[k] *= w.size;
      m[12] -= toCamera[0] * w.back * H - across[0] * w.side * H; m[13] -= toCamera[1] * w.back * H - across[1] * w.side * H; m[14] += w.up * H;
      aside(() => drawAll([{ ...draws[0], model: m }], 2), w.dark);
    }
    if (scene.mirror) {
      aside(() => { gl.frontFace(gl.CW); drawAll(draws, 0, true); gl.frontFace(gl.CCW); }, scene.mirror.strength);
    }
    gl.enable(gl.DEPTH_TEST);
    drawAll(draws, 0);
    const rgb = new Uint8Array(size * size * 4);
    gl.readPixels(0, 0, size, size, gl.RGBA, gl.UNSIGNED_BYTE, rgb);

    // The mask: the same scene, the middle mug white and everything else black, depth-tested,
    // so what covers the mug is not mug.
    gl.bindFramebuffer(gl.FRAMEBUFFER, idTarget);
    gl.bindRenderbuffer(gl.RENDERBUFFER, idColour); gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA8, size, size);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, idColour);
    gl.bindRenderbuffer(gl.RENDERBUFFER, idDepth); gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, size, size);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, idDepth);
    // First the mug alone (how much of it there is), then everything (how much shows).
    const count = () => { const px = new Uint8Array(size * size * 4); gl.readPixels(0, 0, size, size, gl.RGBA, gl.UNSIGNED_BYTE, px); let n = 0; for (let i = 0; i < px.length; i += 4) n += px[i] > 127; return n; };
    gl.clearColor(0, 0, 0, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniform1i(u.mode, 1);
    gl.uniformMatrix4fv(u.model, false, draws[0].model);
    gl.bindVertexArray(target.vao); gl.drawArrays(gl.TRIANGLES, 0, target.count);
    const whole = count();
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    for (const d of draws) {
      gl.uniform1i(u.mode, d.opening ? 3 : d.target ? 1 : 2);
      gl.uniformMatrix4fv(u.model, false, d.model);
      gl.bindVertexArray(d.geometry.vao); gl.drawArrays(gl.TRIANGLES, 0, d.count ?? d.geometry.count);
    }
    const ids = new Uint8Array(size * size * 4);
    gl.readPixels(0, 0, size, size, gl.RGBA, gl.UNSIGNED_BYTE, ids);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    textures.forEach((t) => gl.deleteTexture(t));
    if (bg.own) gl.deleteTexture(bg.texture);

    // Flip to rows top-first, finish like a camera (exposure, vignette, noise), the mask, the
    // handle's part of it (drawn red in the mask pass) and the opening's (yellow: the inner wall
    // and the drink, what is seen through the rim; nothing in a view from the side).
    const image = new ImageData(size, size), mask = new Uint8Array(size * size), handle = new Uint8Array(size * size), opening = new Uint8Array(size * size);
    const { noise, exposure, vignette } = scene.finish, gain = 2 ** exposure;
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      const src = ((size - 1 - y) * size + x) * 4, dst = (y * size + x) * 4;
      const dx = x / size - 0.5, dy = y / size - 0.5, v = 1 - vignette * (dx * dx + dy * dy) * 2;
      for (let k = 0; k < 3; k++) image.data[dst + k] = rgb[src + k] * gain * v + (r.next() - 0.5) * 510 * noise;
      image.data[dst + 3] = 255;
      mask[y * size + x] = ids[src] > 127 ? 1 : 0;
      handle[y * size + x] = ids[src] > 127 && ids[src + 1] < 128 ? 1 : 0;
      opening[y * size + x] = ids[src] > 127 && ids[src + 1] > 127 && ids[src + 2] < 128 ? 1 : 0;
    }
    const visible = mask.reduce((a, b) => a + b, 0) / (size * size);
    const hidden = whole ? 1 - (visible * size * size) / whole : 1;
    return { image, mask, handle, opening, quality: scene.finish.jpeg, meta: { seed, studio: !!scene.studio, mug: target.mug, camera: { tilt: c.tilt, azimuth: c.azimuth, fov: c.fov }, visible, hidden: +hidden.toFixed(3), things: scene.things.length, front: scene.things.some((t) => t.front) } };
  };
}

// The inverse of a 4×4 matrix (column-major), for the room backdrop's view directions.
function invert(m) {
  const a = Array.from(m), o = new Float32Array(16);
  const [a00, a01, a02, a03, a10, a11, a12, a13, a20, a21, a22, a23, a30, a31, a32, a33] = a;
  const b00 = a00 * a11 - a01 * a10, b01 = a00 * a12 - a02 * a10, b02 = a00 * a13 - a03 * a10, b03 = a01 * a12 - a02 * a11;
  const b04 = a01 * a13 - a03 * a11, b05 = a02 * a13 - a03 * a12, b06 = a20 * a31 - a21 * a30, b07 = a20 * a32 - a22 * a30;
  const b08 = a20 * a33 - a23 * a30, b09 = a21 * a32 - a22 * a31, b10 = a21 * a33 - a23 * a31, b11 = a22 * a33 - a23 * a32;
  const det = 1 / (b00 * b11 - b01 * b10 + b02 * b09 + b03 * b08 - b04 * b07 + b05 * b06);
  o[0] = (a11 * b11 - a12 * b10 + a13 * b09) * det; o[1] = (a02 * b10 - a01 * b11 - a03 * b09) * det;
  o[2] = (a31 * b05 - a32 * b04 + a33 * b03) * det; o[3] = (a22 * b04 - a21 * b05 - a23 * b03) * det;
  o[4] = (a12 * b08 - a10 * b11 - a13 * b07) * det; o[5] = (a00 * b11 - a02 * b08 + a03 * b07) * det;
  o[6] = (a32 * b02 - a30 * b05 - a33 * b01) * det; o[7] = (a20 * b05 - a22 * b02 + a23 * b01) * det;
  o[8] = (a10 * b10 - a11 * b08 + a13 * b06) * det; o[9] = (a01 * b08 - a00 * b10 - a03 * b06) * det;
  o[10] = (a30 * b04 - a31 * b02 + a33 * b00) * det; o[11] = (a21 * b02 - a20 * b04 - a23 * b00) * det;
  o[12] = (a11 * b07 - a10 * b09 - a12 * b06) * det; o[13] = (a00 * b09 - a01 * b07 + a02 * b06) * det;
  o[14] = (a31 * b01 - a30 * b03 - a32 * b00) * det; o[15] = (a20 * b03 - a21 * b01 + a22 * b00) * det;
  return o;
}

// A model seen in the table (z = 0) as in a mirror.
const mirrored = (m) => Float32Array.from(m, (v, i) => (i % 4 === 2 ? -v : v));

// --- textures --------------------------------------------------------------------------

function canvasTexture(gl, source, repeat) {
  const t = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, repeat ? gl.REPEAT : gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  return t;
}

// The outside's decoration as a texture (u around the mug, v from the rim down).
function decorationTexture(gl, d, base, photos) {
  const c = new OffscreenCanvas(512, 256), g = c.getContext("2d");
  g.fillStyle = base; g.fillRect(0, 0, 512, 256);
  const [a, b] = d.colours;
  if (d.kind === "stripes") {
    g.save(); g.translate(256, 128); g.rotate(d.angle); g.translate(-400, -400);
    for (let i = 0; i < d.count * 3; i++) if (i % 2) { g.fillStyle = i % 4 === 1 ? a : b; g.fillRect(0, (800 / (d.count * 3)) * i, 800, 800 / (d.count * 3)); }
    g.restore();
  } else if (d.kind === "dots") {
    g.fillStyle = a;
    for (let y = 0; y < d.count; y++) for (let x = 0; x < d.count * 2; x++) { g.beginPath(); g.arc((x + 0.5 + (y % 2) * 0.5) * (512 / (d.count * 2)), (y + 0.5) * (256 / d.count), 64 / d.count, 0, 7); g.fill(); }
  } else if (d.kind === "band") {
    g.fillStyle = a; g.fillRect(0, 256 * (0.2 + 0.4 * d.crop[0]), 512, 256 * (0.08 + 0.2 * d.crop[1]));
  } else if (d.kind === "picture" && photos.length) {
    const p = photos[Math.floor(d.photo * photos.length)].bitmap, s = d.crop[2];
    const w = p.width * s * 0.6, h = p.height * s * 0.6, x = (p.width - w) * d.crop[0], y = (p.height - h) * d.crop[1];
    const across = 512 * (0.3 + 0.5 * d.crop[2]);
    g.drawImage(p, x, y, w, h, 256 - across / 2, 30, across, 196);
  } else if (d.kind === "decal" || d.kind === "allover") {
    printed(g, d, photos);
  }
  return canvasTexture(gl, c, true);
}

// --- printed decorations (scene.js, from seed 124000) ------------------------------------
// The texture runs round the cup from the handle (u = 0 at the handle, x = 0 and 512 here), so a
// motif near either end sits beside it; each is drawn twice, 512 apart, to wrap across.

const INKS = ["#e8b51f", "#f4efe2", "#4c7a34", "#2c4f8f", "#b5303b", "#e49cb3", "#6a4a8c", "#e07a28", "#1f1f1f", "#1d3557",
  "#2a7f7a", "#8c1c2c", "#c8a14a", "#7da34a", "#d9d2c0", "#3a2a1f"];
const LEAVES = ["#4c7a34", "#2f5d2a", "#7da34a", "#5f7f5a", "#3b6b4f", "#6b8f3a"];
const WORDS = ["COFFEE", "TEA", "Bonjour", "Good Morning", "LOVE", "Paris", "Est. 1923", "Kaffe", "Fika", "Café", "MOM", "Hello",
  "BEST DAD", "Earl Grey", "Espresso", "Cheers", "Home", "Sunday", "Merci", "London", "Bloom", "Garden", "1984", "No. 7"];
const FONTS = ["serif", "sans-serif", "cursive", "fantasy", "monospace", "Georgia", "Times New Roman", "Arial Black", "Courier New"];

function printed(g, d, photos) {
  const r = rng(d.seed), ink = () => r.pick(INKS);
  // Each motif is drawn once on its own canvas (centre E, E), then stamped at x, x - 512 and
  // x + 512, so the copies either side of the handle are the same print.
  const stamp = (x, y, E, draw) => {
    const c = new OffscreenCanvas(Math.ceil(2 * E), Math.ceil(2 * E)), q = c.getContext("2d");
    draw(q, E, E);
    for (const dx of [0, -512, 512]) g.drawImage(c, x - E + dx, y - E);
  };
  const leaf = (q, x, y, s, a, colour) => {
    q.save(); q.translate(x, y); q.rotate(a); q.fillStyle = colour;
    q.beginPath(); q.moveTo(-s / 2, 0); q.quadraticCurveTo(0, -s * 0.38, s / 2, 0); q.quadraticCurveTo(0, s * 0.38, -s / 2, 0); q.fill();
    q.strokeStyle = "rgba(255,255,255,0.35)"; q.lineWidth = Math.max(1, s / 30); q.beginPath(); q.moveTo(-s / 2, 0); q.lineTo(s / 2, 0); q.stroke();
    q.restore();
  };
  const flower = (q, x, y, s, petal, centre) => {
    const n = r.int(5, 12), turn = r.next() * 6.3, layers = r.chance(0.4) ? 2 : 1, leaves = 2 + r.int(0, 2);
    for (let k = 0; k < leaves; k++) leaf(q, x + Math.cos(turn + k * 2.1) * s * 0.9, y + Math.sin(turn + k * 2.1) * s * 0.9, s * r.range(0.5, 0.9), turn + k * 2.1, r.pick(LEAVES));
    for (let l = 0; l < layers; l++) for (let i = 0; i < n; i++) {
      const a = turn + (i + l * 0.5) * (2 * Math.PI) / n, len = s * (l ? 0.65 : 1) * r.range(0.85, 1.1);
      q.save(); q.translate(x + Math.cos(a) * len * 0.5, y + Math.sin(a) * len * 0.5); q.rotate(a);
      const grad = q.createLinearGradient(-len / 2, 0, len / 2, 0);
      grad.addColorStop(0, centre); grad.addColorStop(0.35, petal); grad.addColorStop(1, petal);
      q.fillStyle = grad; q.beginPath(); q.ellipse(0, 0, len / 2, len * r.range(0.16, 0.3), 0, 0, 7); q.fill(); q.restore();
    }
    q.fillStyle = centre; q.beginPath(); q.arc(x, y, s * r.range(0.12, 0.25), 0, 7); q.fill();
  };
  const sprig = (q, x, y, s, colour) => {
    const a = r.range(-1.2, 1.2) - Math.PI / 2, n = r.int(4, 9);
    q.strokeStyle = colour; q.lineWidth = Math.max(1.5, s / 25);
    q.beginPath(); q.moveTo(x, y); q.quadraticCurveTo(x + Math.cos(a + 0.4) * s, y + Math.sin(a + 0.4) * s, x + Math.cos(a) * s * 2, y + Math.sin(a) * s * 2); q.stroke();
    for (let i = 1; i <= n; i++) { const t = i / (n + 1); leaf(q, x + Math.cos(a) * s * 2 * t, y + Math.sin(a) * s * 2 * t, s * 0.45 * (1.2 - t * 0.6), a + (i % 2 ? 0.9 : -0.9), colour); }
  };
  const word = (q, x, y, s, colour, text, font, outline) => {
    q.save(); q.translate(x, y); q.rotate(r.range(-0.12, 0.12)); q.font = `${r.chance(0.5) ? "bold " : ""}${Math.round(s)}px ${font}`;
    q.textAlign = "center"; q.textBaseline = "middle";
    if (outline) { q.lineWidth = Math.max(1, s / 12); q.strokeStyle = outline; q.strokeText(text, 0, 0); }
    q.fillStyle = colour; q.fillText(text, 0, 0); q.restore();
  };
  const emblem = (q, x, y, s, colour, text) => {
    q.save(); q.translate(x, y); q.strokeStyle = colour; q.fillStyle = colour; q.lineWidth = Math.max(1.5, s / 14);
    if (r.chance(0.5)) { q.beginPath(); q.arc(0, 0, s, 0, 7); q.stroke(); q.beginPath(); q.arc(0, 0, s * 0.82, 0, 7); q.stroke(); }
    else { q.beginPath(); q.moveTo(-s * 0.8, -s); q.lineTo(s * 0.8, -s); q.lineTo(s * 0.8, s * 0.2); q.quadraticCurveTo(0, s * 1.2, -s * 0.8, s * 0.2); q.closePath(); q.stroke(); }
    q.font = `bold ${Math.round(s * 0.42)}px ${r.pick(FONTS)}`; q.textAlign = "center"; q.textBaseline = "middle"; q.fillText(text.slice(0, 7), 0, 0); q.restore();
  };
  const patch = (q, x, y, s, bitmap, crop) => {
    const pc = new OffscreenCanvas(Math.ceil(s * 2), Math.ceil(s * 2)), m = pc.getContext("2d");
    const w = bitmap.width * crop[2], h = bitmap.height * crop[2];
    m.drawImage(bitmap, (bitmap.width - w) * crop[0], (bitmap.height - h) * crop[1], w, h, 0, 0, s * 2, s * 2);
    m.globalCompositeOperation = "destination-in";
    const fade = m.createRadialGradient(s, s, s * r.range(0.3, 0.7), s, s, s); fade.addColorStop(0, "rgba(0,0,0,1)"); fade.addColorStop(1, "rgba(0,0,0,0)");
    m.fillStyle = fade; m.beginPath(); m.ellipse(s, s, s, s * r.range(0.6, 1), r.next(), 0, 7); m.fill();
    q.drawImage(pc, x - s, y - s);
  };
  const motif = (x, y, s) => {
    const kind = r.pick(["flower", "flower", "flower", "sprig", "word", "word", "emblem", "patch"]);
    if (kind === "flower") { const a = ink(), b = ink(); stamp(x, y, s * 2.2, (q, cx, cy) => flower(q, cx, cy, s, a, b)); }
    else if (kind === "sprig") { const c = r.pick(LEAVES); stamp(x, y, s * 2.6, (q, cx, cy) => sprig(q, cx, cy, s, c)); }
    else if (kind === "word") { const size = s * r.range(0.6, 1.1), c = ink(), t = r.pick(WORDS), f = r.pick(FONTS), o = r.chance(0.3) ? ink() : null; stamp(x, y, Math.max(size * t.length * 0.45, size), (q, cx, cy) => word(q, cx, cy, size, c, t, f, o)); }
    else if (kind === "emblem") { const c = ink(), t = r.pick(WORDS); stamp(x, y, s * 1.2, (q, cx, cy) => emblem(q, cx, cy, s, c, t)); }
    else if (photos.length) { const b = photos[Math.floor(r.next() * photos.length)].bitmap, crop = [r.next(), r.next(), r.range(0.3, 0.8)]; stamp(x, y, s * 1.3, (q, cx, cy) => patch(q, cx, cy, s * 1.3, b, crop)); }
  };
  if (d.kind === "decal") {
    const n = r.int(1, 4);
    for (let i = 0; i < n; i++) {
      // most cups get one motif beside the handle (the texture's ends), the rest anywhere
      const x = i === 0 && r.chance(0.6) ? (r.chance(0.5) ? r.range(10, 140) : r.range(372, 502)) : r.range(0, 512);
      motif(x, r.range(55, 200), r.range(28, 85));
    }
  } else {
    const size = r.range(8, 22), step = size * r.range(2.2, 3.6), kind = r.pick(["flower", "sprig", "dot", "heart", "star"]), a = ink(), b = ink();
    for (let y = step / 2; y < 256; y += step) for (let x = Math.round(y / step) % 2 ? step / 2 : 0; x < 512; x += step) {
      const jx = x + r.range(-step, step) * 0.2, jy = y + r.range(-step, step) * 0.2;
      if (kind === "flower") stamp(jx, jy, size * 2.2, (q, cx, cy) => flower(q, cx, cy, size, a, b));
      else if (kind === "sprig") { const c = r.pick(LEAVES); stamp(jx, jy, size * 1.6, (q, cx, cy) => sprig(q, cx, cy, size * 0.6, c)); }
      else {
        const colour = r.chance(0.5) ? a : b;
        stamp(jx, jy, size, (q, cx, cy) => {
          q.fillStyle = colour; q.beginPath();
          if (kind === "dot") q.arc(cx, cy, size * 0.4, 0, 7);
          else if (kind === "heart") { q.moveTo(cx, cy + size * 0.4); q.bezierCurveTo(cx - size, cy - size * 0.3, cx - size * 0.3, cy - size * 0.8, cx, cy - size * 0.25); q.bezierCurveTo(cx + size * 0.3, cy - size * 0.8, cx + size, cy - size * 0.3, cx, cy + size * 0.4); }
          else for (let k = 0; k < 10; k++) { const rr = k % 2 ? size * 0.2 : size * 0.5, aa = (k * Math.PI) / 5 - Math.PI / 2; q[k ? "lineTo" : "moveTo"](cx + Math.cos(aa) * rr, cy + Math.sin(aa) * rr); }
          q.fill();
        });
      }
    }
  }
  if (d.lines) {
    const colour = d.lines === "gold" ? "#c9a14a" : d.lines === "silver" ? "#b9bcc0" : "#2a2a2a";
    g.fillStyle = colour;
    g.fillRect(0, r.range(1, 6), 512, r.range(2, 5));
    if (r.chance(0.6)) g.fillRect(0, r.range(238, 250), 512, r.range(2, 4));
  }
}

// The background: a crop of a background photo (tables, counters, cafés), sometimes blurred
// like a shallow focus; or, sometimes, a plain gradient (a studio sweep).
function background(gl, bg, photos, r) {
  if (!bg.procedural && photos.length) {
    const p = photos[Math.floor(bg.photo * photos.length)], s = bg.crop[2];
    return { texture: p.texture(gl), crop: [r.next() * (1 - s), r.next() * (1 - s), s, s], own: false };
  }
  const c = new OffscreenCanvas(64, 64), g = c.getContext("2d"), grad = g.createLinearGradient(0, 0, 0, 64);
  grad.addColorStop(0, bg.colours[0]); grad.addColorStop(1, bg.colours[1]);
  g.fillStyle = grad; g.fillRect(0, 0, 64, 64);
  return { texture: canvasTexture(gl, c, false), crop: [0, 0, 1, 1], own: true };
}

// --- simple things: lathed (glass, bottle, fruit, plate), a box, a spoon ---------------------

function makeShape(gl, program, kind) {
  const lathe = (pts) => { // pts: [radius, height] from the bottom up, in units of the thing's size
    const seg = 48, pos = [], nrm = [], uv = [];
    for (let i = 0; i < pts.length - 1; i++) for (let j = 0; j < seg; j++) {
      const quad = [[i, j], [i + 1, j], [i + 1, j + 1], [i, j], [i + 1, j + 1], [i, j + 1]];
      for (const [a, b] of quad) {
        const t = (b / seg) * 2 * Math.PI, [rr, z] = pts[a], [r0, z0] = pts[Math.max(a - 1, 0)], [r1, z1] = pts[Math.min(a + 1, pts.length - 1)];
        pos.push(rr * Math.cos(t), rr * Math.sin(t), z);
        const dz = z1 - z0, dr = r1 - r0, l = Math.hypot(dz, dr) || 1;
        nrm.push((dz / l) * Math.cos(t), (dz / l) * Math.sin(t), -dr / l);
        uv.push(b / seg, 1 - z / pts[pts.length - 1][1]);
      }
    }
    return { pos, nrm, uv, radius: Math.max(...pts.map((p) => p[0])) };
  };
  const box = (sx, sy, sz) => {
    const pos = [], nrm = [], uv = [];
    const faces = [[[1, 0, 0], [0, 1, 0], [0, 0, 1]], [[-1, 0, 0], [0, -1, 0], [0, 0, 1]], [[0, 1, 0], [-1, 0, 0], [0, 0, 1]], [[0, -1, 0], [1, 0, 0], [0, 0, 1]], [[0, 0, 1], [1, 0, 0], [0, 1, 0]]];
    for (const [n, a, b] of faces) for (const [i, j] of [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]]) {
      const p = [0, 1, 2].map((k) => (n[k] * 0.5 + a[k] * (i - 0.5) + b[k] * (j - 0.5)) * [sx, sy, sz][k] + (k === 2 ? sz / 2 : 0));
      pos.push(...p); nrm.push(...n); uv.push(i, 1 - j);
    }
    return { pos, nrm, uv, radius: Math.hypot(sx, sy) / 2 };
  };
  const g = {
    glass: () => lathe([[0.3, 0], [0.32, 0.05], [0.36, 1]]),
    bottle: () => lathe([[0.22, 0], [0.24, 0.05], [0.24, 1.1], [0.1, 1.45], [0.08, 1.7]]),
    fruit: () => lathe(Array.from({ length: 13 }, (_, i) => { const a = (i / 12) * Math.PI; return [Math.sin(a) * 0.38 + 0.001, 0.38 - Math.cos(a) * 0.38]; })),
    plate: () => lathe([[0.001, 0], [0.5, 0.01], [0.75, 0.06], [0.76, 0.08]]),
    box: () => box(0.9, 0.6, 1.1),
    spoon: () => box(0.12, 1.4, 0.04),
    // A saucer (its well holds the cup's foot), a liquid's surface, and a stylised hand:
    // fingers (a capsule along its height, laid down by the scene), a palm, a forearm.
    saucer: () => lathe([[0.001, 0], [0.32, 0.005], [0.36, 0.02], [0.33, 0.03], [0.45, 0.035], [0.5, 0.06], [0.52, 0.07]]),
    disc: () => lathe([[0.001, 0], [1, 0], [1, 0.002]]),
    finger: () => lathe(Array.from({ length: 11 }, (_, i) => { const a = (i / 10) * Math.PI; return [Math.max(0.001, Math.sin(Math.min(a * 3, Math.PI / 2)) * Math.sin(Math.min((Math.PI - a) * 3, Math.PI / 2)) * 0.5), (1 - Math.cos(a)) * 2.2]; })),
    palm: () => box(0.25, 0.75, 0.7),
    arm: () => lathe([[0.001, 0], [0.2, 0.02], [0.22, 1.6], [0.001, 1.62]]),
  }[kind]();
  const n = g.pos.length / 3;
  return { vao: vao(gl, program, { p: [new Float32Array(g.pos), 3], n: [new Float32Array(g.nrm), 3], uv: [new Float32Array(g.uv), 2], light: [new Float32Array(n).fill(1), 1], region: [new Float32Array(n), 1] }), count: n, radius: g.radius };
}

// --- GL and matrix helpers ---------------------------------------------------------------

function program(gl, vs, fs) {
  const p = gl.createProgram();
  for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
    const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  return p;
}

function uniforms(gl, p) {
  const out = {};
  for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
    const { name } = gl.getActiveUniform(p, i);
    out[name] = gl.getUniformLocation(p, name);
  }
  return out;
}

function vao(gl, p, attributes) {
  const v = gl.createVertexArray();
  gl.bindVertexArray(v);
  for (const [name, [data, size]] of Object.entries(attributes)) {
    const loc = gl.getAttribLocation(p, name);
    if (loc < 0) continue;
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
  }
  gl.bindVertexArray(null);
  return v;
}

const linear = (hex) => [1, 3, 5].map((i) => (parseInt(hex.slice(i, i + 2), 16) / 255) ** 2.2);
