// Componente de chat reutilizado por /cliente y /lider
function esc(s){return String(s ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function md(text){
  if (window.marked && window.DOMPurify) return DOMPurify.sanitize(marked.parse(text));
  return esc(text).replace(/\*\*(.+?)\*\*/g,"<b>$1</b>").replace(/\n/g,"<br>");
}
function makeChat({role, box, input, form, chips, resetBtn, hello}){
  const key = "session-" + role;
  let sid = sessionStorage.getItem(key);
  if(!sid){ sid = Math.random().toString(36).slice(2,12); sessionStorage.setItem(key, sid); }
  const add = (cls, html) => { const d=document.createElement("div"); d.className="msg "+cls; d.innerHTML=html; box.appendChild(d); box.scrollTop=box.scrollHeight; return d; };
  if (hello) add("bot", md(hello));
  async function send(text){
    if(!text.trim()) return;
    add("me", esc(text)); input.value="";
    const t = add("bot typing", "Pensando…");
    try{
      const r = await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({session_id:sid,message:text,role})});
      const j = await r.json();
      t.className="msg bot"; t.innerHTML = md(j.reply || j.detail || "Sin respuesta");
      (j.charts || []).forEach(spec => renderChart(t, spec));
    }catch(e){ t.className="msg bot"; t.textContent="Error de conexión: "+e; }
    box.scrollTop = box.scrollHeight;
    if (window.onChatReply) window.onChatReply();
  }
  // sugerencias: una fila desplazable que se oculta tras la primera pregunta (botón 💡 para volver a verlas)
  const chipBox = (chips && chips.length) ? chips[0].parentElement : null;
  let toggle = null;
  if (chipBox) {
    toggle = document.createElement("button"); toggle.type = "button"; toggle.className = "chips-toggle";
    toggle.textContent = "💡 Ver sugerencias"; toggle.style.display = "none";
    chipBox.parentElement.insertBefore(toggle, chipBox);
    toggle.addEventListener("click", () => { const h = chipBox.classList.toggle("hidden");
      toggle.textContent = h ? "💡 Ver sugerencias" : "✕ Ocultar sugerencias"; });
  }
  const collapseChips = () => { if (chipBox && !chipBox.classList.contains("hidden")) {
    chipBox.classList.add("hidden"); toggle.style.display = "block"; toggle.textContent = "💡 Ver sugerencias"; } };
  form.addEventListener("submit", e => { e.preventDefault(); collapseChips(); send(input.value); });
  (chips||[]).forEach(c => c.addEventListener("click", () => { collapseChips(); send(c.dataset.text || c.textContent); }));
  if(resetBtn) resetBtn.addEventListener("click", async () => {
    await fetch("/api/chat/reset",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({session_id:sid,message:"reset",role})});
    sessionStorage.removeItem(key); location.reload();
  });
  return {send};
}

// Dibuja una gráfica que viene del servidor (datos calculados desde la base, no por el LLM)
const PALETTE = ["#4f46e5","#c4320a","#12825b","#b54708","#7a5af8","#0e9384"];
function renderChart(container, spec){
  const box = document.createElement("div"); box.className = "chartbox";
  box.innerHTML = `<b style="font-size:12px">${esc(spec.title)}</b>`;
  container.appendChild(box);
  if (window.Chart){
    const cv = document.createElement("canvas"); box.appendChild(cv);
    new Chart(cv, {type: spec.type, data: {labels: spec.labels, datasets: spec.datasets.map((d,i)=>({label:d.label, data:d.data,
      backgroundColor: spec.type==="pie" ? PALETTE : PALETTE[i%PALETTE.length], borderColor: PALETTE[i%PALETTE.length], tension:.3}))},
      options: {indexAxis: spec.type==="bar" && spec.labels.length>5 ? "y" : "x", plugins:{legend:{display: spec.datasets.length>1 || spec.type==="pie"}}}});
  } else {  // sin librería de gráficas: tabla con los mismos datos
    box.innerHTML += "<table>" + spec.labels.map((l,i)=>`<tr><td>${esc(l)}</td>${spec.datasets.map(d=>`<td>${esc(d.data[i])}</td>`).join("")}</tr>`).join("") + "</table>";
  }
  const src = document.createElement("div"); src.className="src"; src.textContent = "Fuente: " + spec.source; box.appendChild(src);
}
