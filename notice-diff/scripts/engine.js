/* Local notice reconciliation. No IO; all dates are wall-clock (UTC+8 labels). */
(function (g) {
"use strict";
const labels={id:"编号",title:"事项",group:"组别",when:"时间",due:"截止",where:"地点",task:"任务"};
const aliases={编号:"id",事项:"title",标题:"title",班级:"group",组别:"group",时间:"when",活动时间:"when",截止:"due",截止日期:"due",提交截止:"due",地点:"where",任务:"task",要求:"task"};
const outcomes={add:"新增",cancel:"取消",reschedule:"改期",change:"变更",unchanged:"未变化",review:"待确认",distinct:"不同事项"};
const dkeys=["when","due","where","task"], dayms=86400000;
function dateObj(y,m,d){ if(y<1900||y>2199)return null; const t=new Date(Date.UTC(y,m-1,d));return t.getUTCFullYear()===y&&t.getUTCMonth()===m-1&&t.getUTCDate()===d?t:null; }
function iso(d){return d.toISOString().slice(0,10);}
function baseDate(s){const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(s||"");return m&&dateObj(+m[1],+m[2],+m[3]);}
function temporal(raw,base){
 const m=/^(\d{4}-\d{1,2}-\d{1,2}|\d{4}年\d{1,2}月\d{1,2}日|\d{1,2}月\d{1,2}日|今天|明天|后天|(?:本|下)周[一二三四五六日天])(?:\s*[（(]?(?:周|星期)([一二三四五六日天])[）)]?)?(?:\s*(\d{1,2})[:：](\d{2}))?$/.exec(raw);
 if(!m)return null;let d,dt=m[1];const x=dt.match(/\d+/g),b=baseDate(base);
 if(x?.length===3)d=dateObj(+x[0],+x[1],+x[2]);
 else if(x?.length===2){if(!b||(+x[0]!==b.getUTCMonth()+1))return null;d=dateObj(b.getUTCFullYear(),+x[0],+x[1]);}
 else {if(!b)return null;let delta=({今天:0,明天:1,后天:2})[dt];if(delta==null){delta="一二三四五六日".indexOf(dt.at(-1).replace("天","日"))-((b.getUTCDay()+6)%7)+(dt[0]==="下"?7:0);} d=new Date(+b+delta*dayms);}
 if(!d||m[2]&&"日一二三四五六"[d.getUTCDay()]!==m[2].replace("天","日")||m[3]&&(+m[3]>23||+m[4]>59))return null;
 return iso(d)+(m[3]?" "+m[3].padStart(2,"0")+":"+m[4]:"");
}
function parse(raw,base){
 const f={},notes=[],ev=[],h={};let action="",past=false;const unknown=[];
 const clean=s=>s.trim();
 function note(s){if(!notes.includes(s))notes.push(s);}
 function val(k,v,txt,start){
  v=clean(v);if(!v){note(labels[k]+"为空");return;}
  const norm=(k==="when"||k==="due")?temporal(v,base):v;
  if(norm==null)note(labels[k]+"的日期、星期或钟点无法唯一确定");
  if((k==="where"||k==="task")&&/(?:或|待定|另行|可能|暂定|取消|改为|不变|不确定|原定|改到|如若|如果|视情况|不在|尚未|除非|拟定|时间[:：]|地点[:：]|截止[:：]|任务[:：]|编号[:：]|【|[？?])/.test(v))note(labels[k]+"含选择、转述或不确定表达");
  if(f[k]&&f[k].value!==norm)note(labels[k]+"出现了不同值");
  const p={key:k,value:norm,quote:txt,start,end:start+txt.length};
  f[k]=p;ev.push(p);
 }
 function act(a,s,i){if(action&&action!==a)note("同一条通知含互相冲突的动作");action=a;ev.push({key:"action",value:a,quote:s,start:i,end:i+s.length});}
 for(const seg of raw.matchAll(/[^，,；;。\n\r]+/g)){
  let s=seg[0].trim(),i=seg.index+seg[0].indexOf(s);if(!s)continue;
  let br=/^【([^【】]{1,80})】/.exec(s);if(br){val("title",br[1],br[0],i);i+=br[0].length;s=s.slice(br[0].length);i+=s.length-s.trimStart().length;s=s.trim();if(!s)continue;}
  let q=/^(?:原通知|原定|原文引用)[：:]?\s*(.+)$/.exec(s);
  if(q){ev.push({key:"quote",value:"original",quote:s,start:i,end:i+s.length});past=true;const item=/^(时间|截止|地点|任务)[：:]\s*(.+)$/.exec(q[1]);if(!item){note("引用未标清字段，不能验证是否正是这一次");}else{const k=aliases[item[1]];if(h[k])note("原文同字段重复");h[k]={v:item[2],k};}continue;}
  if(/^(?:现通知|现定|现|调整后)[：:]\s*/.test(s)){const m=/^(?:现通知|现定|现|调整后)[：:]\s*/.exec(s);s=s.slice(m[0].length);i+=m[0].length;}
  const k=/^(编号|事项|标题|班级|组别|时间|活动时间|截止日期|提交截止|截止|地点|任务|要求)\s*(?:[：:]|现改为|调整为|改为|改到|改至|延至|提前至)\s*(.+)$/.exec(s);
  if(k){val(aliases[k[1]],k[2],s,i);continue;}
  if(/^(?:新增(?:活动|事项)?|新建(?:活动|事项)?)$/.test(s)){act("add",s,i);continue;}
  if(/^(?:活动|本次活动|本次会议|本次|该事项|会议)?(?:已|正式)?取消$/.test(s)){act("cancel",s,i);continue;}
  if(/^(?:照常|无变更|其他不变|其余不变|时间地点不变)$/.test(s)){act("same",s,i);continue;}
  if(/^(?:更新通知|通知更新|变更通知|通知|更正|更新)$/.test(s))continue;
  unknown.push(s);ev.push({key:"unknown",value:null,quote:s,start:i,end:i+s.length});
 }
 if(unknown.length)note("有未识别的表述，不能保证没有其他变化");
 if(past&&!Object.keys(f).some(k=>dkeys.includes(k))&&!action)note("只有引用，没有明确的新内容");
 return {f,action,notes,ev,h};
}
function compare(input){
 if(typeof input!=="object"||!input)throw new Error("输入须为对象");
 const {old="",next="",oldDate="",newDate="",sameInstance=false}=input;if([old,next,oldDate,newDate].some(x=>typeof x!=="string")||typeof sameInstance!=="boolean")throw new Error("通知和发送日期应为文本；sameInstance 应为布尔值");
 if(old.length>8000||next.length>8000)throw new Error("每条最多 8000 字");
 const a=parse(old,oldDate),b=parse(next,newDate),vals=(p,k)=>p.f[k]?.value,notes=[...a.notes,...b.notes],delta=[];
 const output=(kind,identity)=>({kind,label:outcomes[kind],identity,notes:[...new Set(notes)],changes:delta,evidence:{old:a.ev,next:b.ev},realWrites:0});
 const caution=s=>{notes.push(s);return output("review","未确认");};
 if(!next.trim())return caution("缺少新通知");
 if((oldDate&&!baseDate(oldDate))||(newDate&&!baseDate(newDate)))return caution("发送日期格式无效");
 if(oldDate&&newDate&&oldDate>newDate)return caution("更新通知的发送日期早于原通知");
 if(!old.trim()){
  if(!notes.length&&b.action==="add"&&vals(b,"title")&&dkeys.some(k=>vals(b,k))){dkeys.filter(k=>vals(b,k)).forEach(k=>delta.push({field:k,before:null,after:vals(b,k)}));return output("add","仅新通知（未检查真实日历是否已有）");}
  return caution("缺少原通知；只有明确新增且字段可读才可预览新增");
 }
 if(["id","group","title"].some(k=>vals(a,k)&&vals(b,k)&&vals(a,k)!==vals(b,k))){if(notes.length)return output("review","标识冲突或文本有歧义");notes.push("编号、组别或标题不一致，不合并；若是更名，须人工核实");return output("distinct","标识不一致");}
 if((a.f.id||b.f.id)&&(!a.f.id||!b.f.id))return caution("仅一条有编号，不能核对");
 if(a.action==="cancel")return caution("原事项已经取消，不能据此判断是否恢复或重发");
 if(b.action==="add")return caution("已有原通知但新版标为新增，可能不是同一次事项");
 if(notes.length)return output("review","需核对原句");
 if(!a.f.title&&!a.f.id)return caution("原通知缺少可辨识的标题或唯一编号");
 for(const [k,q] of Object.entries(b.h)){const v=(k==="when"||k==="due")?temporal(q.v,newDate):q.v;if(!v||v!==vals(a,k))return caution("新版引用与原通知的"+labels[k]+"对不上");}
 let identity=a.f.id&&b.f.id?"相同单次事项编号":sameInstance?"用户确认指同一次事项":null;
 if(!identity&&old.trim()===next.trim()&&oldDate===newDate)return output("unchanged","逐字相同，仅比较文本");
 if(!identity)return caution("标题相同也可能是另一场；请核对后手动确认同一次事项，或使用单次编号");
 if(b.action==="cancel"){if(dkeys.some(k=>b.f[k]))return caution("既取消又提供新的字段，可能只取消一个环节");return output("cancel",identity);}
 for(const k of dkeys){if(!b.f[k])continue;const before=vals(a,k)??null,after=vals(b,k);if((k==="when"||k==="due")&&before&&before.includes(" ")!==after.includes(" "))return caution("新旧时间精度不同，不能猜测钟点");if(before!==after)delta.push({field:k,before,after});}
 if(!delta.length&&!dkeys.some(k=>b.f[k])&&b.action!=="same")return caution("未找到明确变化或照常声明");
 if(b.action==="same"&&delta.length&&b.ev.some(e=>e.key==="action"&&!["其余不变","其他不变"].includes(e.quote)))return caution("照常声明与字段变化冲突");
 return output(delta.some(c=>["when","due"].includes(c.field))?"reschedule":delta.length?"change":"unchanged",identity);
}
const api={compare,temporal,labels,outcomes};if(typeof module!=="undefined"&&module.exports)module.exports=api;else g.NoticeDiff=api;
})(globalThis);
