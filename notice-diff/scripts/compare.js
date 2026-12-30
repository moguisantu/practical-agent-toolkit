#!/usr/bin/env node
"use strict";
const fs=require("node:fs"),{compare}=require("./engine.js");try{if(process.argv.length!==3)throw Error("用法：node scripts/compare.js 输入.json（或 - 从标准输入读取）");
const data=JSON.parse(fs.readFileSync(process.argv[2]==="-"?0:process.argv[2],"utf8"));process.stdout.write(JSON.stringify(compare(data),null,2)+"\n");
}catch(e){console.error(e.message);process.exitCode=2;}