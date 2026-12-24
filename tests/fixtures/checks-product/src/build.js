import { mkdirSync, writeFileSync } from "node:fs";
import { page } from "./page.js";

mkdirSync("dist", { recursive: true });
writeFileSync("dist/index.html", page("Checks"));
