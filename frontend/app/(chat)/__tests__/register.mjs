// Lets `node --test` load the TypeScript sources, which import each other without file extensions.
import { register } from "node:module";
register("./resolve.mjs", import.meta.url);
