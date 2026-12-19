/* 한국어 활용 도우미: 글→수어(원형 찾기) · 수어→글(자연스러운 문장 만들기) */
const HB=0xAC00;
const isH=c=>{const n=c.charCodeAt(0);return n>=HB&&n<=0xD7A3};
const dec=c=>{const n=c.charCodeAt(0)-HB;return{c:Math.floor(n/588),v:Math.floor(n%588/28),j:n%28}};
const com=(c,v,j)=>String.fromCharCode(HB+c*588+v*28+(j||0));
const hasJ=w=>{const c=w[w.length-1];return c&&isH(c)&&dec(c).j>0};
const jo=(w,a,b)=>w+(hasJ(w)?a:b); // 받침에 따라 조사 고르기

/* ── 글 → 수어: 활용된 낱말에서 원형 후보 만들기 ── */
const V={A:0,AE:1,EO:4,E:5,YEO:6,O:8,WA:9,WAE:10,OE:11,U:13,WO:14,EU:18,I:20};
const J={B:17,SS:20,L:8,N:4};
// 마지막 글자를 원래 모양으로 되돌린 줄기 후보들
function stems(b){
  const out=new Set([b]);if(!b)return out;
  const L=b[b.length-1],pre=b.slice(0,-1);if(!isH(L))return out;
  const d=dec(L);
  const put=(c,v,j)=>out.add(pre+com(c,v,j));
  let {c,v,j}=d;
  if(j===J.SS){put(c,v,0);j=0} // 갔→가, 했→하, 왔→와
  const tryV=(vv)=>{const s=pre+com(c,vv,0);out.add(s)};
  if(j===0){
    if(v===V.WA)tryV(V.O);           // 봐→보, 와→오
    if(v===V.WO){tryV(V.U);if(c===11&&pre){const p=pre[pre.length-1];if(isH(p)){const q=dec(p);if(q.j===0)out.add(pre.slice(0,-1)+com(q.c,q.v,J.B))}}} // 줘→주, 반가워→반갑
    if(v===V.AE){tryV(V.A)}          // 해→하
    if(v===V.WAE)tryV(V.OE);         // 돼→되
    if(v===V.YEO)tryV(V.I);          // 마셔→마시
    if(v===V.EO||v===V.A){tryV(V.EU);// 써→쓰, 바빠→바쁘
      if(c===5&&pre){const p=pre[pre.length-1];if(isH(p)){const q=dec(p);if(q.j===J.L)out.add(pre.slice(0,-1)+com(q.c,q.v,0)+"르")}}} // 몰라→모르
  }
  return out;
}
const ENDINGS=["았었어요","었었어요","겠습니다","했습니다","았습니다","었습니다","습니다","ㅂ니다","했어요","았어요","었어요","였어요","하세요","으세요","셨어요","세요","할게요","을게요","게요","할래요","을래요","래요","했다","았다","었다","였다","한다","는다","어요","아요","여요","해요","네요","지요","니까","는데","지만","면서","고","서","면","죠","요","어","아","해","다","니","냐","자"];
function lemmaCands(tok){
  const out=[];const add=s=>{if(s&&!out.includes(s))out.push(s)};
  add(tok);
  const bases=[tok];
  for(const e of ENDINGS){if(e==="ㅂ니다")continue;if(tok.length>e.length&&tok.endsWith(e))bases.push(tok.slice(0,-e.length))}
  // ㅂ니다: 갑니다→가
  if(tok.endsWith("니다")&&tok.length>2){const L=tok[tok.length-3];if(isH(L)){const d=dec(L);if(d.j===J.B)bases.push(tok.slice(0,-3)+com(d.c,d.v,0))}}
  for(const b of bases){add(b);for(const s of stems(b)){add(s+"다");add(s+"하다")}}
  return out;
}

/* ── 수어 → 글: 원형(…다)을 해요체로 ── */
function haeyo(w){
  if(/(요|니다|세요|까)$/.test(w))return w;
  if(!w.endsWith("다")||w.length<2)return w;
  const s=w.slice(0,-1),L=s[s.length-1],pre=s.slice(0,-1);
  if(!isH(L))return w;
  const {c,v,j}=dec(L);
  if(s.endsWith("하"))return pre+"해요";
  if(j===0){
    if(v===V.EU){ // 르/ㅡ
      if(c===5&&pre){const p=pre[pre.length-1],q=dec(p);const bright=q.v===V.A||q.v===V.O;return pre.slice(0,-1)+com(q.c,q.v,J.L)+(bright?"라요":"러요")}
      const p=pre&&pre[pre.length-1];const bright=p&&isH(p)&&[V.A,V.O].includes(dec(p).v);return pre+com(c,bright?V.A:V.EO,0)+"요"}
    if(v===V.A||v===V.EO||v===V.AE||v===V.E||v===V.YEO)return s+"요"; // 가요, 서요, 내요
    if(v===V.O)return pre+com(c,V.WA,0)+"요";   // 와요, 봐요
    if(v===V.U)return pre+com(c,V.WO,0)+"요";   // 줘요
    if(v===V.I)return pre+com(c,V.YEO,0)+"요";  // 마셔요
    if(v===V.OE)return pre+com(c,V.WAE,0)+"요"; // 돼요
    return s+"어요";
  }
  if(j===J.B&&s.length>=2&&!["입","잡","좁","씹","굽","뽑"].includes(L))return pre+com(c,v,0)+"워요"; // 반갑다→반가워요
  if(v===V.A||v===V.O)return s+"아요";
  return s+"어요";
}
function connect(w){ // 문장 중간의 동사: …고
  if(!w.endsWith("다"))return w;return w.slice(0,-1)+"고"}

const QW=new Set(["무엇","뭐","어디","언제","누구","왜","어떻게","몇","얼마"]);
const PRON=new Set(["나","저","너","우리","그","그녀","당신"]);
const TIMEW=new Set(["오늘","어제","내일","지금","아침","점심","저녁","밤","낮","주말","나중","요즘","항상","매일","다시","같이","천천히","빨리","많이","조금","정말","진짜","아주","매우","또","먼저"]);
const MOVEV=/(가다|오다|다니다|도착하다|들어가다|나가다|돌아가다|가요|와요|가고|오고)$/;
const isVerb=w=>/다$/.test(w)||/(요|니다|세요)$/.test(w);
/* 낱말 목록 → 자연스러운 문장 */
function naturalize(words){
  if(!words.length)return "";
  const ws=words.map(w=>w.trim()).filter(Boolean);
  const vi=[];ws.forEach((w,i)=>{if(isVerb(w))vi.push(i)});
  const lastV=vi.length?vi[vi.length-1]:-1;
  const q=ws.some(w=>QW.has(w));
  const parts=ws.map((w,i)=>{
    if(isVerb(w)){return i===lastV&&i===ws.length-1?haeyo(w):(i===lastV?haeyo(w):connect(w))}
    if(QW.has(w)&&i===ws.length-1&&lastV<0)return ({"무엇":"뭐예요","뭐":"뭐예요","왜":"왜요","어떻게":"어떻게 해요","몇":"몇이에요","얼마":"얼마예요"})[w]||w+"예요";
    if(QW.has(w)||TIMEW.has(w)||i===ws.length-1)return w;
    if(lastV<0&&QW.has(ws[ws.length-1])&&i===ws.length-2&&!PRON.has(w))return jo(w,"이","가");
    const nextV=ws.slice(i+1).find(isVerb);
    if(PRON.has(w)||i===0&&nextV&&ws.length>=3)return jo(w,"은","는");
    if(nextV&&MOVEV.test(nextV))return w+"에";
    if(nextV)return jo(w,"을","를");
    return w;
  });
  if(lastV<0&&ws.length>=2&&!QW.has(ws[ws.length-1])){const L=parts.length-1;parts[L]=jo(parts[L],"이에요","예요")}
  let s=parts.join(" ");
  if(q&&!/[?]$/.test(s))s+="?";else if(!/[.?!]$/.test(s)&&ws.length>=2)s+=".";
  return s;
}
if(typeof module!=="undefined")module.exports={lemmaCands,haeyo,naturalize,stems};
