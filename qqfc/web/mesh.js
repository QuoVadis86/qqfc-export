// Static, local mesh inspector. All transforms are relative to the model's bounds.
// Mesh space is Y-up. The view is orthographic to keep part proportions intact.
function setupMesh(canvas, model) {
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
  const unit = (a) => {
    const len = Math.hypot(...a) || 1;
    return a.map((v) => v / len);
  };
  const sub = (a, b) => a.map((v, j) => v - b[j]);
  const vertex = (p, i) => [p[3 * i], p[3 * i + 1], p[3 * i + 2]];
  const lo = [Infinity, Infinity, Infinity],
    hi = lo.map((x) => -x);
  const parts = model.parts.filter(
    (p) => p.positions?.length >= 9 && p.indices?.length >= 3,
  );
  if (!parts.length) throw Error("模型没有可用三角面");
  for (const p of parts)
    p.positions.forEach((v, i) => {
      lo[i % 3] = Math.min(lo[i % 3], v);
      hi[i % 3] = Math.max(hi[i % 3], v);
    });
  const center = lo.map((v, i) => (v + hi[i]) / 2),
    radius = Math.hypot(...sub(hi, lo)) / 2 || 1;
  const extent = hi.map((v, i) => (v - center[i]) / radius);
  const meshes = parts.map((p) => {
    const pos = Float32Array.from(
      p.positions,
      (v, i) => (v - center[i % 3]) / radius,
    );
    const ns =
      p.normals?.length === pos.length
        ? Float32Array.from(p.normals)
        : new Float32Array(pos.length);
    if (!ns.some(Boolean)) {
      for (let i = 0; i < p.indices.length; i += 3) {
        const a = vertex(pos, p.indices[i]),
          b = vertex(pos, p.indices[i + 1]),
          c = vertex(pos, p.indices[i + 2]);
        const n = cross(sub(b, a), sub(c, a));
        for (let k = 0; k < 3; k++)
          for (let j = 0; j < 3; j++) ns[3 * p.indices[i + k] + j] += n[j];
      }
    }
    const color = /^#[\da-f]{6}$/i.test(p.color) ? p.color : "#a5bac9";
    const rgb = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16) / 255);
    return { pos, ns, rgb, part: p };
  });
  let yaw,
    pitch,
    magnification,
    drag,
    closed = false;
  function orientation() {
    const eye = [
      Math.sin(yaw) * Math.cos(pitch),
      Math.sin(pitch),
      Math.cos(yaw) * Math.cos(pitch),
    ];
    const right = [Math.cos(yaw), 0, -Math.sin(yaw)];
    return { eye, right, up: cross(eye, right) };
  }
  const gl = canvas.getContext("webgl", {
    antialias: true,
    alpha: true,
    preserveDrawingBuffer: true,
  });
  const resources = [];
  const render = gl ? webglRenderer() : softwareRenderer();
  function draw() {
    if (closed) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const width = Math.round(canvas.clientWidth * dpr),
      height = Math.round(canvas.clientHeight * dpr);
    if (!width || !height) return;
    if (width !== canvas.width || height !== canvas.height) {
      canvas.width = width;
      canvas.height = height;
    }
    const axes = orientation();
    const scale = magnification * Math.min(width * 0.42, height * 0.73);
    render({ ...axes, width, height, scale });
  }
  function reset() {
    yaw = 0.96;
    pitch = 0.32;
    magnification = 1;
    draw();
  }
  function zoom(factor) {
    magnification = clamp(magnification * factor, 0.35, 5);
    draw();
  }
  function webglRenderer() {
    const compile = (stage, src) => {
      const shader = gl.createShader(stage);
      gl.shaderSource(shader, src);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS))
        throw Error(gl.getShaderInfoLog(shader));
      return shader;
    };
    const program = gl.createProgram();
    resources.push(() => gl.deleteProgram(program));
    for (const [stage, src] of [
      [
        gl.VERTEX_SHADER,
        `
       precision mediump float;
       attribute vec3 position,normal;
       attribute vec2 uv;
       uniform vec3 right,up,eye;
       uniform vec2 scale;
       varying vec3 N,P;
       varying vec2 T;
       void main(){
         P=position;
         N=normal/max(length(normal),0.00001);
         T=uv;
         gl_Position=vec4(dot(position,right)*scale.x,dot(position,up)*scale.y,
           -dot(position,eye)*0.25,1.0);
       }`,
      ],
      [
        gl.FRAGMENT_SHADER,
        `
       precision mediump float;
       uniform vec3 eye,paint,extent;
       uniform bool floorPass,textured;
       uniform sampler2D albedo;
       varying vec3 N,P;
       varying vec2 T;
       void main(){
         if(floorPass){
           float distanceFromCenter=length(P.xz);
           float halo=1.0-smoothstep(0.87,1.32,distanceFromCenter);
           float rim=1.0-smoothstep(0.0,0.008,abs(distanceFromCenter-1.07));
           vec2 foot=P.xz/max(extent.xz,vec2(0.05));
           float shade=1.0-smoothstep(0.40,1.35,length(foot));
           vec3 surface=mix(vec3(0.18,0.27,0.32),vec3(0.008,0.018,0.032),shade);
           gl_FragColor=vec4(surface+vec3(0.08,0.38,0.32)*rim,halo*(0.37+shade*0.56));
           return;
         }
         vec3 n=normalize(N+vec3(0.00001));
         if(dot(n,eye)<0.0)n=-n;
         vec3 base=paint;
         if(textured)base=texture2D(albedo,T).rgb;
         vec3 light=normalize(vec3(0.25,0.85,0.52));
         float diffuse=max(0.0,dot(n,light));
         float fresnel=pow(1.0-clamp(dot(n,eye),0.0,1.0),3.0);
         float glint=pow(max(dot(n,normalize(light+eye)),0.0),42.0);
         vec3 r=reflect(-eye,n);
         float softbox=smoothstep(0.60,0.96,r.y);
         float strip=1.0-smoothstep(0.0,0.085,abs(r.y-0.28));
         float ground=smoothstep(-extent.y,-extent.y+0.25,P.y);
         vec3 color=base*(0.49+0.17*n.y+0.48*diffuse);
         color+=vec3(0.87,0.94,1.0)*(0.17*softbox+0.13*strip+0.46*glint);
         color+=fresnel*vec3(0.24,0.45,0.52);
         // Roll off very bright highlights without flattening white paint.
         color*=0.76+0.24*ground;
         vec3 excess=max(color-0.75,vec3(0.0));
         color=min(color,vec3(0.75))+excess/(1.0+4.0*excess);
         gl_FragColor=vec4(color,1.0);
       }`,
      ],
    ]) {
      const shader = compile(stage, src);
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS))
      throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    const uniforms = {};
    for (const k of [
      "eye",
      "right",
      "up",
      "scale",
      "paint",
      "extent",
      "floorPass",
      "textured",
      "albedo",
    ])
      uniforms[k] = gl.getUniformLocation(program, k);
    gl.uniform3fv(uniforms.extent, extent);
    gl.uniform1i(uniforms.albedo, 0);
    const attr = ["position", "normal", "uv"].map((a) =>
      gl.getAttribLocation(program, a),
    );
    const buffer = (kind, data) => {
      const b = gl.createBuffer();
      gl.bindBuffer(kind, b);
      gl.bufferData(kind, data, gl.STATIC_DRAW);
      resources.push(() => gl.deleteBuffer(b));
      return b;
    };
    const placeholder = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, placeholder);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA,
      1,
      1,
      0,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      new Uint8Array([255, 255, 255, 255]),
    );
    resources.push(() => gl.deleteTexture(placeholder));
    function prepare({ pos, ns, rgb, part }) {
      const count = part.indices.length;
      const wide = pos.length / 3 > 65535;
      if (wide && !gl.getExtension("OES_element_index_uint"))
        throw Error("此浏览器不支持大模型索引");
      const indices = wide
        ? new Uint32Array(part.indices)
        : new Uint16Array(part.indices);
      const elements = buffer(gl.ELEMENT_ARRAY_BUFFER, indices);
      const hasUV = part.uv?.length === (pos.length / 3) * 2;
      const coords = [pos, ns, hasUV ? new Float32Array(part.uv) : null].map(
        (v) => v && buffer(gl.ARRAY_BUFFER, v),
      );
      let texture = null;
      if (hasUV && /^data:image\/(png|webp|jpeg);base64,/i.test(part.texture)) {
        const img = new Image();
        img.onload = () => {
          if (closed) return;
          texture = gl.createTexture();
          resources.push(() => gl.deleteTexture(texture));
          gl.bindTexture(gl.TEXTURE_2D, texture);
          gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, part.flipY !== false);
          gl.texImage2D(
            gl.TEXTURE_2D,
            0,
            gl.RGBA,
            gl.RGBA,
            gl.UNSIGNED_BYTE,
            img,
          );
          gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
          for (const wrap of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T])
            gl.texParameteri(gl.TEXTURE_2D, wrap, gl.CLAMP_TO_EDGE);
          draw();
        };
        img.src = part.texture;
      }
      return () => {
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, elements);
        coords.forEach((b, i) => {
          if (b) {
            gl.bindBuffer(gl.ARRAY_BUFFER, b);
            gl.enableVertexAttribArray(attr[i]);
            gl.vertexAttribPointer(
              attr[i],
              i === 2 ? 2 : 3,
              gl.FLOAT,
              false,
              0,
              0,
            );
          } else {
            gl.disableVertexAttribArray(attr[i]);
            gl.vertexAttrib3f(attr[i], 0, 0, 0);
          }
        });
        gl.bindTexture(gl.TEXTURE_2D, texture || placeholder);
        gl.uniform1i(uniforms.textured, !!texture);
        gl.uniform3fv(uniforms.paint, rgb);
        gl.drawElements(
          gl.TRIANGLES,
          count,
          wide ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
          0,
        );
      };
    }
    const y = -extent[1] - 0.008;
    const floor = prepare({
      pos: new Float32Array([
        -1.4,
        y,
        -1.4,
        1.4,
        y,
        -1.4,
        1.4,
        y,
        1.4,
        -1.4,
        y,
        1.4,
      ]),
      rgb: [0, 0, 0],
      part: { indices: [0, 1, 2, 2, 3, 0] },
    });
    const draws = meshes.map(prepare);
    return ({ eye, right, up, width, height, scale }) => {
      gl.viewport(0, 0, width, height);
      gl.useProgram(program);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      for (const [k, v] of Object.entries({ eye, right, up }))
        gl.uniform3fv(uniforms[k], v);
      gl.uniform2f(uniforms.scale, (2 * scale) / width, (2 * scale) / height);
      if (eye[1] > 0) {
        gl.disable(gl.DEPTH_TEST);
        gl.enable(gl.BLEND);
        gl.blendFuncSeparate(
          gl.SRC_ALPHA,
          gl.ONE_MINUS_SRC_ALPHA,
          gl.ONE,
          gl.ONE_MINUS_SRC_ALPHA,
        );
        gl.uniform1i(uniforms.floorPass, true);
        floor();
      }
      gl.disable(gl.BLEND);
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      gl.uniform1i(uniforms.floorPass, false);
      draws.forEach((f) => f());
    };
  }
  function softwareRenderer() {
    // A flat shaded painter's algorithm keeps inspection usable without WebGL.
    const ctx = canvas.getContext("2d");
    const triangles = [];
    for (const { pos, rgb, part } of meshes) {
      for (let i = 0; i < part.indices.length; i += 3) {
        const [a, b, c] = [0, 1, 2].map((k) =>
          vertex(pos, part.indices[i + k]),
        );
        const n = unit(cross(sub(b, a), sub(c, a)));
        const intensity = 0.38 + 0.71 * Math.abs(dot(n, [0.42, 0.79, 0.43]));
        triangles.push({
          points: [a, b, c],
          color:
            "rgb(" +
            rgb.map((v) => Math.round(v * 255 * intensity)).join(",") +
            ")",
        });
      }
    }
    return ({ eye, right, up, width, height, scale }) => {
      ctx.clearRect(0, 0, width, height);
      for (const t of triangles)
        t.depth = t.points.reduce((sum, p) => sum + dot(p, eye), 0);
      triangles.sort((a, b) => a.depth - b.depth);
      for (const t of triangles) {
        ctx.fillStyle = ctx.strokeStyle = t.color;
        ctx.lineWidth = 0.55;
        ctx.beginPath();
        for (const p of t.points)
          ctx.lineTo(
            width / 2 + dot(p, right) * scale,
            height / 2 - dot(p, up) * scale,
          );
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
      ctx.fillStyle = "#a1b0c3";
      ctx.font = "12px sans-serif";
      ctx.fillText("简化预览 · 无 WebGL", 16, height - 14);
    };
  }
  canvas.style.touchAction = "none";
  canvas.style.cursor = "grab";
  canvas.onpointerdown = (e) => {
    canvas.setPointerCapture(e.pointerId);
    drag = { x: e.clientX, y: e.clientY, yaw, pitch };
    canvas.style.cursor = "grabbing";
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    yaw = drag.yaw - (e.clientX - drag.x) * 0.009;
    pitch = clamp(drag.pitch + (e.clientY - drag.y) * 0.009, -1.48, 1.48);
    draw();
  };
  canvas.onpointerup =
    canvas.onpointercancel =
    canvas.onlostpointercapture =
      () => {
        drag = null;
        canvas.style.cursor = "grab";
      };
  canvas.onwheel = (e) => {
    e.preventDefault();
    zoom(e.deltaY > 0 ? 0.9 : 1.11);
  };
  canvas.ondblclick = reset;
  const observer = new ResizeObserver(draw);
  observer.observe(canvas);
  reset();
  return {
    reset,
    zoom,
    dispose() {
      closed = true;
      observer.disconnect();
      resources.forEach((release) => release());
      gl?.getExtension("WEBGL_lose_context")?.loseContext();
      canvas.onpointerdown =
        canvas.onpointermove =
        canvas.onpointerup =
        canvas.onpointercancel =
        canvas.onlostpointercapture =
        canvas.onwheel =
        canvas.ondblclick =
          null;
    },
  };
}
