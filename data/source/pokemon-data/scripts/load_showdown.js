// Usage: node load_showdown.js <pokemon-showdown dir> <out.json>   (needs esbuild)
const fs=require('fs'),esbuild=require(require.resolve('esbuild',{paths:[process.cwd(),__dirname]}));
const [,,ps,out]=process.argv;
function load(f){const code=esbuild.transformSync(fs.readFileSync(f,'utf8'),{loader:'ts',format:'cjs'}).code;
 const m={exports:{}};new Function('module','exports','require',code)(m,m.exports,require);return Object.values(m.exports)[0];}
const d=`${ps}/data`,c=`${d}/mods/champions`,r={};
for(const n of ['pokedex','moves','abilities','items'])r[n]=load(`${d}/${n}.ts`);
r.champ_formats=load(`${c}/formats-data.ts`);r.champ_learnsets=load(`${c}/learnsets.ts`);
r.champ_moves=load(`${c}/moves.ts`);r.champ_abilities=load(`${c}/abilities.ts`);
fs.writeFileSync(out,JSON.stringify(r,(k,v)=>typeof v==='function'?undefined:v));
