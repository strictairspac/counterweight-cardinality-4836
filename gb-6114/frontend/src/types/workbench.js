/**
 * @typedef {{id:number, code:string, title:string, description:string, payload:Object, created_by:string}} Case
 * @typedef {{shift_key:string, quota:number, planned:number, granted:number, issued:number, released:number, denied:number, charged:number}} RunQuota
 * @typedef {{id:number, case_id:number, case_title:string, status:string, parameter:number, result:Object|null, quota:RunQuota|null}} Run
 * @typedef {{run_id:number, actor:string, note:string, created_at:number}} Review
 * @typedef {{shift_key:string, starts_at:number, ends_at:number, quota:number, granted:number, issued:number, released:number, denied:number, available:number}} Shift
 */

/** Reject a malformed configuration before rendering its navigation. */
export function validateConfig(config) {
  if (!config || !Array.isArray(config.modules) || config.modules.length !== 4 ||
      !Number.isInteger(config.default_parameter) || !config.title) {
    throw new Error("工作台配置不完整");
  }
  return config;
}
