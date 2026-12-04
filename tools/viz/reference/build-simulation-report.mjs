import fs from 'node:fs/promises';
import { Workbook, SpreadsheetFile } from '@oai/artifact-tool';
const input=JSON.parse((await fs.readFile(new URL('catalog.json',import.meta.url),'utf8')).replace(/^\uFEFF/,''));
const records=new Map();
const add=(entries, source)=>{
 for(const entry of entries){
  const id=entry.robot_name.trim().toLowerCase();
  if(!id) throw new Error('Missing robot identifier');
  const record=records.get(id)??{id,display:entry.robot_display_name||entry.robot_name,axes:entry.axes,online:false,local:false};
  if(record.axes!==entry.axes) throw new Error('Inconsistent axes for '+id);
  record[source]=true;
  records.set(id,record);
 }
};
add(input.online,'online');
for(const entry of input.local){const record=records.get(entry.robot_name.toLowerCase()); if(record) record.local=true;}
const first=['fanuc_m_710ic_70','kawasaki_rs010n','abb_irb_6700_205_2_80','fanuc_lr_mate_200id','abb_irb_4600_40_2_55'];
for(const id of first) if(!records.has(id)) throw new Error('Missing existing project '+id);
const ids=[...first,...[...records.keys()].filter(id=>!first.includes(id)).sort()];
const plan=(axes,id)=>{
 if(/gantry|truss/.test(id)) return '确认各轴行程，分段验证升降、平移和回位。';
 if(axes===3) return '按三轴行程设置短路径，验证各轴限位和回位。';
 if(axes===4) return '按四轴结构生成往返路径，检查升降、回转和限位。';
 if(axes===5) return '验证五轴可达姿态，检查关节限位和回位。';
 if(axes>6) return '确认轴组和运动次序，分组仿真并检查干涉。';
 return '按各轴限位选取关节点，检查自碰撞和回位。';
};
const results=JSON.parse(await fs.readFile(new URL("generation.json",import.meta.url),"utf8"));
const logs=await Promise.all(['model-download-recovery.jsonl','model-download-combined.jsonl'].map(name=>fs.readFile(new URL(name,import.meta.url),'utf8').catch(()=> '')));
const recoveryText=logs.join('\n');
const recovery=new Map(recoveryText.trim().split('\n').filter(Boolean).map(line=>JSON.parse(line)).filter(row=>row.state==='downloaded_with_cdn_crc64').map(row=>[row.id,row]));
const simText=await fs.readFile(new URL('all-trajectory-simulation.jsonl',import.meta.url),'utf8').catch(()=> '');
const completeLines=simText.slice(0,simText.lastIndexOf('\n')+1).split('\n').filter(Boolean);
const simulations=new Map(completeLines.map(line=>{const row=JSON.parse(line);return [row.project,row]}));
const rows=ids.map((id,i)=>{
 const r=records.get(id);
 const seq=String(i+1).padStart(2,'0');
 const name=seq+'_'+id.replace(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,'');
 
 const sim=simulations.get(name);
 if(name==='393_epson_g20_854s' && sim?.status==='fail' && sim.reason.includes('MultiThreadedRendezvous')){
  sim.reason='重测时模型加载失败。Mech-Viz 预期 4 个模型，包中读取到 5 个；模型文件 MD5 与厂商索引一致。';
 }
 const outcome=sim?.status==='pass'?'完成':'未完成';
 const fail=sim?.status==='fail'?' 仿真失败：'+sim.reason.slice(0,110):'';
 if(i===0) return [seq,r.display,r.axes,name,'J1 向右、向左各转约 46°。J2、J3 抬臂，J4、J6 反向转腕，J5 小幅调整，最后回到起点。'+fail,outcome,null];
 
  const result=results[name];
 if(!result) throw new Error('Missing status '+name);
 if(!result.generated) return [seq,r.display,r.axes,name,'未生成：厂商下载接口未提供该型号的模型包。','未完成',null];
 const note=(result.actual_axes!==r.axes?' 按模型参数中 '+result.actual_axes+' 个控制轴编排。':'') + (result.model?(recovery.get(id)?.state==='downloaded_with_cdn_crc64'?' 随附模型包，版本待核对。':(sim?' 随附模型包。':' 随附模型包，待仿真。')):' 缺 3D 模型包。');
 return [seq,r.display,r.axes,name,result.summary+note+fail,outcome,null];
});
const book=Workbook.create();
const name='臂型轨迹台账';
const sheet=book.worksheets.add(name);
const end=rows.length+7;
sheet.showGridLines=false;
const range=(addr)=>sheet.getRange(addr);
const font='Microsoft YaHei';
range('B2:H'+end).format.font={name:font,size:10,color:'#233B50'};
range('B2:H'+end).format.verticalAlignment='center';
range('A1:A'+end).format.columnWidth=2.83203125;
for(const [col,width] of Object.entries({B:67,C:290,D:52,E:355,F:350,G:90,H:290})) range(col+'1:'+col+end).format.columnWidth=width/7;
range('B2').values=[['Mech-Viz 臂型轨迹方案总表']];
range('B2').format.font={name:font,size:14,bold:true,color:'#233B50'};
range('B2:H2').format.rowHeight=23;
range('B2:H2').format.borders={bottom:{style:'thin',color:'#9DB7C6'}};
range('B3').values=[[name]];
range('A5').values=[['x']];
range('A5').format.font={name:font,size:10,color:'#B4C6D0'};
range('B5').values=[['总型号']];
range('C5').formulas=[['=COUNTA(B8:B'+end+')']];
range('D5').values=[['完成']];
range('E5').formulas=[['=COUNTIFS(G8:G'+end+',"完成")']];
range('F5').values=[['未完成']];
range('G5').formulas=[['=COUNTIFS(G8:G'+end+',"未完成")']];

range('B5:H5').format.fill='#E7EFF3';
range('B5:H5').format.rowHeight=18;
range('B6').values=[['口径：本轮已核对 '+simulations.size+' / '+rows.length+' 个型号。完成表示该版轨迹已通过仿真。']];
range('B6').format.font={name:font,size:10,italic:true,color:'#526777'};
range('B7:H7').values=[['序号','臂型','轴数','方案名称（含预定）','轨迹说明','完成状态','下一步计划']];
range('B8:H'+end).values=rows;
const table=sheet.tables.add('B7:H'+end,true,'VizRobotTracks');
table.style='TableStyleLight1';
table.showFilterButton=true;
table.showBandedRows=false;
range('B7:H7').format.fill='#F2F2F2';
range('B7:H7').format.font={name:font,size:10,bold:true,color:'#233B50'};
range('B7:H7').format.horizontalAlignment='center';
range('B7:H7').format.rowHeight=19;
range('B8:H'+end).format.rowHeight=29;
range('B8:H8').format.rowHeight=31;
for(let i=1;i<rows.length;i++){const description=rows[i][4]; const units=[...description].reduce((w,c)=>w+(c.charCodeAt(0)>255?2:1),0); if(units>100) range('B'+(i+8)+':H'+(i+8)).format.rowHeight=14*Math.ceil(units/49);}
for(let i=5;i<rows.length;i++){if(rows[i][1].length>36 || rows[i][3].length>46) range('B'+(i+8)+':H'+(i+8)).format.rowHeight=29;}
range('B8:B'+end).format.horizontalAlignment='center';
range('D8:D'+end).format.horizontalAlignment='center';
range('F8:F'+end).format.horizontalAlignment='center';
range('G8:G'+end).format.horizontalAlignment='center';
for(const c of ['C','E','G','I']) range(c+'8:'+c+end).format.wrapText=true;

range('G8:G'+end).dataValidation={rule:{type:'list',values:['完成','未完成']}};
range('G8:G'+end).conditionalFormats.addCustom('$G8="完成"',{fill:'#DDEFE5',font:{color:'#215743',bold:true}});
range('G8:G'+end).conditionalFormats.addCustom('$G8="未完成"',{fill:'#FFF2D7',font:{color:'#78550E'}});
sheet.freezePanes.freezeRows(7);
book.recalculate();
const passed=rows.filter(row=>row[5]==='完成').length; const expected=[rows.length,passed,rows.length-passed];
const counts=['C5','E5','G5'].map(a=>range(a).values[0][0]);
if(JSON.stringify(expected)!==JSON.stringify(counts)) throw new Error(JSON.stringify({expected,counts}));
console.log(JSON.stringify({counts,online:[...records.values()].filter(r=>r.online).length,head:rows.slice(0,2),last:rows.at(-1)}));
const output=await SpreadsheetFile.exportXlsx(book);
await output.save(new URL('simulation-staged.xlsx',import.meta.url).pathname.replace(/^\//,''));
