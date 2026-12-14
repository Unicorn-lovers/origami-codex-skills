"""Standalone linked views. Only derived numbers and known labels enter the page."""

import json


def render(report):
    payload = json.dumps(
        report, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    return PAGE.replace("##REPORT##", payload.replace("<", r"\u003c"))


PAGE = r"""<!doctype html>
<html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>展開図の構造を読む</title>
<style>
*{box-sizing:border-box}
:root{color:#182f36;background:#f4f3ed;font:15px/1.72 system-ui,sans-serif}
body{max-width:1410px;margin:auto;padding:clamp(14px,4vw,60px)}
h1,h2,p,figure{margin:0}
header,nav,.tools,figcaption,.legend{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header{justify-content:space-between;align-items:flex-end;margin:0 0 25px}
h1{font:600 clamp(25px,3.4vw,42px)/1.4 'Hiragino Mincho ProN',serif;letter-spacing:.04em}
small,code,footer,.legend,figcaption span{color:#586969;font-size:.85rem}
small{letter-spacing:.1em;font-weight:600}
button,select{font:inherit;color:inherit;border:1px solid #c6cfcc;border-radius:6px;background:#fff;padding:7px 11px;cursor:pointer}
button:hover{border-color:#176057}
button[aria-pressed=true]{background:#16564e;color:white;border-color:#16564e}
button span{margin-left:9px;font:600 13px ui-monospace,monospace;opacity:.85}
nav{margin:20px 0}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr)) minmax(260px,.76fr);gap:12px;align-items:start}
figure,aside{background:#fff;border:1px solid #dadfdc;border-radius:10px;overflow:hidden}
figure{display:grid;padding:18px}
figcaption{justify-content:space-between;font-weight:bold}
figcaption span{font-weight:400}
svg{width:100%;aspect-ratio:1;display:block;overflow:visible}
aside{padding:20px;display:grid;gap:14px;min-width:0}
.tools button{width:40px}
.tools select{flex:1;min-width:80px}
h2{font:600 20px/1.5 system-ui,sans-serif;color:#16564e}
.test{background:#edf4ee;padding:12px 14px;border-radius:6px}
.test b{display:block;font-size:13px;color:#16564e;margin-bottom:4px}
#sources{font:13px/1.7 ui-monospace,monospace;overflow-wrap:anywhere;max-height:100px;overflow:auto}
.legend:before{content:"";width:10px;height:10px;border-radius:50%;background:#d79721}
#warning{color:#9a4213;background:#fdf0ce;padding:10px 14px;margin:12px 0}
footer{margin:19px 0;display:grid;gap:6px}
@media(max-width:990px){main{grid-template-columns:repeat(2,minmax(0,1fr))}aside{grid-column:1/-1}}
@media(max-width:560px){:root{font-size:14px}main{gap:6px}figure{padding:9px}figcaption{align-items:start;display:grid;gap:1px}figcaption span{font-size:11px}.legend{font-size:11px}aside{padding:13px}button{padding:6px}button span{margin-left:4px}nav{gap:5px}}
</style>
<header><div><small>創作折り紙　／　構造の観察</small><h1>展開図の構造を読む</h1></div>
<p>紙のどこが、畳むとどこに来るか。<br>同じ場所を二つの図で追えます。</p></header>
<nav id="nav" aria-label="観察する構造"></nav>
<p id="warning" hidden></p>
<main>
<figure><figcaption>展開図<span>紙面の位置</span></figcaption><svg viewBox="-25 -25 550 550" id="cp" role="img" aria-label="展開図での位置"></svg>
<div class="legend">注目点　<span style="color:#a64336">山折り</span> <span style="color:#225c97">谷折り</span> 灰色は未定</div></figure>
<figure><figcaption>仮の投影<span>厚さをゼロとした場合</span></figcaption><svg viewBox="-25 -25 550 550" id="flat" role="img" aria-label="平面に投影した位置"></svg>
<div class="legend">層の上下・見える面は未確認</div></figure>
<aside aria-live="polite"><div class="tools"><button id="prev" aria-label="前の候補">←</button>
<select id="items" aria-label="候補番号"></select><button id="next" aria-label="次の候補">→</button></div>
<h2 id="name"></h2><p id="summary"></p>
<div class="test"><b>次に確かめること</b><p id="probe"></p></div>
<div><small id="src"></small><div id="sources"></div></div></aside>
</main>
<footer><p id="note"></p><code id="hash"></code></footer>
<script type="application/json" id="report">##REPORT##</script>
<script>
const el=id=>document.getElementById(id), r=JSON.parse(el("report").textContent);
const labels={paired_fans:"扇の対",boundary_tips:"細いカド（60°以下）",fans:"放射状の筋",repeated_groups:"反復",crossings:"帯の交差",bands:"平行な帯",runs:"直進する筋",faces:"面",warnings:"要確認"};
const names={alternating:"交互に並ぶ山と谷",partial:"一部だけ交替",parallel:"平行な折り筋",unresolved:"山谷の未確定区間"};
const reasons={odd_degree:"奇数の折り筋",sector_sum:"交互の角度和にずれ",mv_difference:"山と谷の本数差にずれ",unknown_assignment:"山谷が未定"};
const vertices=new Map(), marks=[], borders=[];
for(const f of r.faces){
  f.polygon.forEach((p,i)=>{
    vertices.set(String(p),f.projected?.[i]);
    if(f.across[i]===null)borders.push([p,f.polygon[(i+1)%f.polygon.length]]);
  });
}
for(const run of r.runs)run.edge_sources.forEach((sources,i)=>marks.push({p:run.path[i],q:run.path[i+1],kind:run.assignments[i],sources}));
const consistent=r.projection.status==="consistent";
if(!consistent||r.warnings.length){
  el("warning").hidden=false;
  el("warning").textContent=(consistent?"":"反射の経路が一致しないため投影を保留。")+ (r.warnings.length?"内部頂点の "+r.warnings.length+" か所を要確認。山谷と角度を先に見直してください。":"");
}
el("src").textContent=r.source_index==="fold_edge_0"?"FOLD の元の辺番号（0始まり）":"元の CP の行番号（1始まり）";
el("note").textContent=r.scope+" "+r.projection.assumption+"  各図は別倍率で拡大。展開図は上が y の正方向です。";
el("hash").textContent="SHA-256  "+r.sha256.slice(0,16)+"…  /  仮分割 "+r.virtual_splits+" ・中継点の統合 "+r.merged_joints;
const buttons=new Map(), select=el("items");
let mode;
function draw(id,entry,points,secondary,area){
  const flat=id==="flat", panel=el(id);
  if(flat&&!consistent){
    panel.innerHTML='<text x="250" y="250" font-size="22" text-anchor="middle" fill="#8b4519">閉路のずれにより投影保留</text>';return;
  }
  const view=p=>flat?vertices.get(String(p)):p;
  let x=Infinity,y=Infinity,X=-Infinity,Y=-Infinity;
  for(const face of r.faces)for(const pt of face.polygon){const [a,b]=view(pt);x=Math.min(x,a);y=Math.min(y,b);X=Math.max(X,a);Y=Math.max(Y,b)}
  const scale=500/Math.max(X-x,Y-y);
  function xy(p){const [a,b]=view(p);return [250+(a-(X+x)/2)*scale,250-(b-(Y+y)/2)*scale]}
  const line=(a,b,color,w)=>'<path d="M'+xy(a)+'L'+xy(b)+'" stroke="'+color+'" stroke-width="'+w+'" fill="none"/>';
  const face=(f,color)=>'<polygon points="'+f.polygon.map(xy).join(" ")+'" fill="'+color+'"/>';
  const spot=(p,color,radius)=>{const [a,b]=xy(p);return '<circle cx="'+a+'" cy="'+b+'" r="'+radius+'" fill="'+color+'" stroke="#fff" stroke-width="2"/>'};
  const lines=new Set(entry.source_ids);
  let parts=[];
  for(const f of r.faces) parts.push(face(f,"#f4f6f5"));
  for(const i of area) parts.push(face(r.faces[i],"#cce7dd"));
  for(const [a,b] of borders)parts.push(line(a,b,flat?"#9aacab":"#566a6b",1.6));
  const highlight=[];
  for(const m of marks){
    if(m.sources.some(i=>lines.has(i)))highlight.push(m);
    else parts.push(line(m.p,m.q,"#a9b6b9",1.2));
  }
  for(const m of highlight)parts.push(line(m.p,m.q,{M:"#bd493a",V:"#225c97",U:"#6b6c70"}[m.kind],4.6));
  if(!flat)for(const p of secondary)parts.push(spot(p,"#307c6a",8));
  for(const p of points)parts.push(spot(p,"#d79721",10));
  panel.innerHTML=parts.join("");
}
function show(i){
  select.selectedIndex=(i+r[mode].length)%r[mode].length;
  const item=r[mode][select.selectedIndex];
  let points=item.point?[item.point]:[], secondary=[], area=item.faces||[];
  let name=labels[mode], text="", probe=item.probe;
  switch(mode){
    case "paired_fans":
      name="一対の扇が囲む紙端";secondary=item.roots;
      text="緑の二点を結ぶ根元の幅 "+item.base.toFixed(1)+"、そこから紙端までの高さ "+item.depth.toFixed(1)+"（原図単位）。紙端の仮の開き角は "+item.span_deg.toFixed(1)+"°。外形に出るかは要確認。";break;
    case "boundary_tips":
      name="開き角 "+item.span_deg.toFixed(2)+"°";
      if(item.coincident===null)text="局所角から見た候補。投影位置は未確定。";
      else if(item.coincident.length){
        secondary=item.coincident.map(j=>r.boundary_tips[j].point);
        text="緑の点（番号 "+item.coincident.join("、")+"）が同じ位置に重なります。独立したカドの本数は未確定です。";
      }else text="他の候補とは違う場所に来ます。先端が見えるかは未確認です。";
      break;
    case "fans":
      name=item.degree+" 本の折り筋が集まる点";
      text=(item.mirror_local?"周囲の配置は左右対称。":"山谷や隣接点も含めると局所の鏡映対称は未検出。")+" 反時計回りに "+item.assignments+"。";break;
    case "repeated_groups":
      name=item.members.length+" か所で似た配置";points=item.members.map(m=>m.point);
      text="山谷、角度、長さの比と隣の頂点を照合しました。向きや大きさ、鏡映を許して比べています。";break;
    case "crossings":
      points=item.intersections.map(m=>m.point);name=points.length+" か所の交差";
      text=(item.complete?"全組が交差。":"一部だけが交差。")+(item.switching_band===null?"同じ方向だけが反転する規則は未確認。":"帯 "+item.switching_band+" だけが各交点で山谷を入れ替えます。");break;
    case "bands":
      name=names[item.kind];text=item.runs.length+" 本が共通の範囲に並びます。最初の断面の山谷は "+item.sections[0].assignments+"。";break;
    case "runs":
      points=item.switches;name="直進する筋の山谷";text=item.assignments+" ｜ 途中で山谷が切り替わる点が "+points.length+" か所。";
      probe="途中で交わる筋の前後で、同じ方向に押してよいかを見直す。";break;
    case "faces":
      area=[item.id];text="隣の面の番号は "+item.across.map(a=>a===null?"外周":a).join("、")+"。";
      probe="面を一枚だけ動かすときに、どの辺を共有する面が一緒に動くかを追う。";break;
    case "warnings":
      name="内部頂点を要確認";text=item.reasons.map(x=>reasons[x]).join("、");
      probe="元図に戻り、全筋を平坦に畳む前提が妥当か、割当、交点、入力精度を確認する。";break;
  }
  el("name").textContent=name;el("summary").textContent=text;el("probe").textContent=probe;
  el("sources").textContent=item.source_ids.join(" · ");
  draw("cp",item,points,secondary,area);draw("flat",item,points,secondary,area);
}
function choose(k){
  mode=k;
  for(const [key,b] of buttons)b.setAttribute("aria-pressed",key===k);
  select.replaceChildren(...r[k].map((item,i)=>new Option(labels[k]+" "+i,i)));
  show(0);
}
for(const [k,label] of Object.entries(labels)){
  if(!r[k].length)continue;
  const b=document.createElement("button");b.textContent=label;
  const n=document.createElement("span");n.textContent=r[k].length;b.append(n);
  b.onclick=()=>choose(k);buttons.set(k,b);el("nav").append(b);
}
select.onchange=()=>show(select.selectedIndex);
el("prev").onclick=()=>show(select.selectedIndex-1);el("next").onclick=()=>show(select.selectedIndex+1);
choose(r.warnings.length?"warnings":buttons.keys().next().value);
</script></html>"""
