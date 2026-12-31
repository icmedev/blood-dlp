/* Hero ink water.
   A small WebGL2 fragment shader paints slow crimson ink behind the wordmark. It pauses when
   the hero is off screen or the tab is hidden, and draws one still frame when the visitor asks
   for reduced motion. If WebGL is unavailable the CSS gradient behind the canvas stays visible. */

(() => {
  const canvas = document.getElementById("ink-field");
  const field = canvas && canvas.closest(".ink-field");
  if (!canvas || !field) return;

  const gl = canvas.getContext("webgl2", {
    antialias: false,
    alpha: false,
    depth: false,
    stencil: false,
    premultipliedAlpha: false,
    powerPreference: "low-power",
  });
  if (!gl) return;

  const vertexSource = `#version 300 es
in vec2 a_pos;
void main() {
  gl_Position = vec4(a_pos, 0.0, 1.0);
}`;

  const fragmentSource = `#version 300 es
precision highp float;

uniform vec2 u_res;
uniform float u_time;
uniform vec2 u_pointer;
uniform vec4 u_pulse;
out vec4 outColor;

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float a = hash(i);
  float b = hash(i + vec2(1.0, 0.0));
  float c = hash(i + vec2(0.0, 1.0));
  float d = hash(i + vec2(1.0, 1.0));
  return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

float fbm(vec2 p) {
  float v = 0.0;
  float a = 0.55;
  mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
  for (int i = 0; i < 4; i++) {
    v += a * noise(p);
    p = m * p + vec2(3.1, 1.7);
    a *= 0.5;
  }
  return v;
}

void main() {
  vec2 uv = gl_FragCoord.xy / u_res;
  vec2 p = (gl_FragCoord.xy - 0.5 * u_res) / u_res.y;
  float t = u_time * 0.035;

  vec2 q = vec2(p.x * 1.05 + u_pointer.x * 0.09 - 0.35, p.y - (u_pointer.y - 0.5) * 0.12);
  vec2 warp = vec2(
    fbm(q * 2.5 + vec2(t, -0.6 * t)),
    fbm(q * 2.5 + vec2(-0.7 * t, 0.8 * t) + 5.2)
  );
  float body = fbm(q * 4.2 + warp * 2.4 + vec2(0.4 * t, 0.0));
  body = smoothstep(0.42, 0.74, body);
  float filaments = fbm(q * 7.5 + warp * 3.1 - vec2(0.3 * t, 0.2 * t));
  body += smoothstep(0.58, 0.86, filaments) * body * 0.45;

  float leftBleed = smoothstep(0.88, 0.02, uv.x);
  float topPool = smoothstep(0.18, 0.62, uv.y);
  float rightFade = smoothstep(0.92, 0.18, uv.x);
  float pool = exp(-pow((uv.x - 0.04) * 2.2, 2.0) - pow((uv.y - 0.67) * 2.6, 2.0));
  float mask = clamp(leftBleed * (0.2 + pool * 1.25) * rightFade * topPool, 0.0, 1.0);

  float ring = 0.0;
  if (u_pulse.w > 0.0 && u_pulse.z >= 0.0 && u_pulse.z < 2.5) {
    vec2 delta = uv - u_pulse.xy;
    delta.x *= u_res.x / u_res.y;
    float radius = 0.03 + u_pulse.z * 0.16;
    float band = exp(-pow((length(delta) - radius) * 18.0, 2.0));
    ring = band * smoothstep(2.5, 0.0, u_pulse.z) * 0.35;
  }
  float ink = clamp(body * mask + ring * leftBleed * topPool, 0.0, 1.0);

  vec3 ground = vec3(0.0353, 0.0353, 0.0353);
  vec3 deep = vec3(0.17, 0.016, 0.036);
  vec3 red = vec3(0.48, 0.045, 0.09);
  vec3 hot = vec3(0.8627, 0.1216, 0.2275);
  vec3 col = mix(ground, deep, smoothstep(0.05, 0.42, ink));
  col = mix(col, red, smoothstep(0.38, 0.82, ink));
  col = mix(col, hot, smoothstep(0.78, 1.0, ink) * 0.25);

  float grain = (hash(gl_FragCoord.xy + floor(u_time * 24.0)) - 0.5) * 0.02;
  col += grain;

  float vig = smoothstep(1.15, 0.35, length((uv - vec2(0.5, 0.5)) * vec2(1.0, 1.15)));
  col *= mix(0.75, 1.0, vig);

  outColor = vec4(col, 1.0);
}`;

  function compile(type, source) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      gl.deleteShader(shader);
      return null;
    }
    return shader;
  }

  const vertex = compile(gl.VERTEX_SHADER, vertexSource);
  const fragment = compile(gl.FRAGMENT_SHADER, fragmentSource);
  if (!vertex || !fragment) return;

  const program = gl.createProgram();
  if (!program) return;
  gl.attachShader(program, vertex);
  gl.attachShader(program, fragment);
  gl.linkProgram(program);
  gl.deleteShader(vertex);
  gl.deleteShader(fragment);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return;
  }

  const buffer = gl.createBuffer();
  const position = gl.getAttribLocation(program, "a_pos");
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);

  const resLocation = gl.getUniformLocation(program, "u_res");
  const timeLocation = gl.getUniformLocation(program, "u_time");
  const pointerLocation = gl.getUniformLocation(program, "u_pointer");
  const pulseLocation = gl.getUniformLocation(program, "u_pulse");

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const pointer = { x: 0.5, y: 0.5 };
  const target = { x: 0.5, y: 0.5 };
  const pulse = { x: 0.5, y: 0.5, at: -1 };
  const start = performance.now();
  let raf = 0;
  let last = 0;
  let visible = true;

  function resize() {
    const rect = field.getBoundingClientRect();
    if (!rect.width || !rect.height) return false;
    const scale = Math.min(window.devicePixelRatio || 1, 1.5) * 0.75;
    const width = Math.max(1, Math.round(rect.width * scale));
    const height = Math.max(1, Math.round(rect.height * scale));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    return true;
  }

  function draw(now) {
    if (!resize()) return;
    pointer.x += (target.x - pointer.x) * 0.06;
    pointer.y += (target.y - pointer.y) * 0.06;
    const pulseAge = pulse.at < 0 ? 99 : Math.max(0, (now - pulse.at) / 1000);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.useProgram(program);
    gl.uniform2f(resLocation, canvas.width, canvas.height);
    gl.uniform1f(timeLocation, (now - start) / 1000);
    gl.uniform2f(pointerLocation, pointer.x, pointer.y);
    gl.uniform4f(pulseLocation, pulse.x, pulse.y, pulseAge, pulse.at < 0 ? 0 : 1);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    canvas.dataset.shown = "";
  }

  function tick(now) {
    if (!visible || document.hidden) {
      raf = 0;
      return;
    }
    raf = requestAnimationFrame(tick);
    if (now - last < 32) return;
    last = now;
    draw(now);
  }

  function startLoop() {
    if (reducedMotion.matches) {
      draw(start);
      return;
    }
    if (!raf && visible && !document.hidden) raf = requestAnimationFrame(tick);
  }

  function pointOnField(event) {
    const rect = field.getBoundingClientRect();
    return {
      x: Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
      y: Math.min(1, Math.max(0, 1 - (event.clientY - rect.top) / rect.height)),
    };
  }

  field.parentElement.addEventListener("pointermove", (event) => {
    const point = pointOnField(event);
    target.x = point.x;
    target.y = point.y;
  }, { passive: true });

  field.parentElement.addEventListener("pointerdown", (event) => {
    const point = pointOnField(event);
    target.x = point.x;
    target.y = point.y;
    pulse.x = point.x;
    pulse.y = point.y;
    pulse.at = performance.now();
    if (reducedMotion.matches) draw(pulse.at);
    else startLoop();
  }, { passive: true });

  const observer = new IntersectionObserver((entries) => {
    visible = entries[0].isIntersecting;
    if (visible) startLoop();
    else if (raf) {
      cancelAnimationFrame(raf);
      raf = 0;
    }
  }, { threshold: 0 });
  observer.observe(field);

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      if (raf) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
    } else {
      startLoop();
    }
  });

  window.addEventListener("resize", () => {
    if (reducedMotion.matches) draw(start);
  }, { passive: true });

  reducedMotion.addEventListener("change", () => {
    if (reducedMotion.matches) {
      if (raf) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
      draw(start);
    } else {
      startLoop();
    }
  });

  startLoop();
})();
