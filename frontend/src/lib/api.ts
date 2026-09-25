/** 后端接口封装。
 *
 * 为什么统一放这里？
 *   组件里不该出现 URL 字符串 —— 万一接口路径改了，只改这一个文件。
 */

const JSON_HEADERS = { 'Content-Type': 'application/json' }

export interface Schema {
  columns: string[]
  dtypes: Record<string, string>
  row_count: number
  missing: Record<string, number>
  head: Record<string, unknown>[]
}

export interface Session {
  id: string
  title: string
  dataset_id: string
  created_at: string
}

async function check<T>(r: Response): Promise<T> {
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return r.json() as Promise<T>
}

export function uploadDataset(file: File) {
  const fd = new FormData()
  fd.append('file', file)
  return fetch('/api/datasets', { method: 'POST', body: fd }).then((r) =>
    check<{ dataset_id: string; name: string; schema: Schema }>(r),
  )
}

/** 按 id 取数据集信息 —— 切换历史会话时用来把顶部和预览区对上。 */
export function getDataset(datasetId: string) {
  return fetch(`/api/datasets/${datasetId}`).then((r) =>
    check<{ dataset_id: string; name: string; schema: Schema }>(r),
  )
}

/** 新建会话。
 *
 * 返回的是**完整的一行**（不只是 id）——
 * 这样前端能直接插进列表，不用再拉一遍。 */
export function createSession(datasetId: string, title: string) {
  return fetch('/api/sessions', {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify({ dataset_id: datasetId, title }),
  }).then((r) => check<{ session_id: string; session: Session }>(r))
}

export function listSessions() {
  return fetch('/api/sessions').then((r) => check<Session[]>(r))
}

/** 重命名会话。同样返回完整行，方便前端对齐。 */
export function renameSession(sessionId: string, title: string) {
  return fetch(`/api/sessions/${sessionId}`, {
    method: 'PATCH',
    headers: JSON_HEADERS,
    body: JSON.stringify({ title }),
  }).then((r) => check<{ ok: boolean; title: string; session: Session }>(r))
}

/** 删除会话及其全部数据。⚠️ 不可恢复 —— 调用方必须先确认。 */
export function deleteSession(sessionId: string) {
  return fetch(`/api/sessions/${sessionId}`, { method: 'DELETE' }).then((r) =>
    check<{ ok: boolean; charts_removed: number }>(r),
  )
}

export function ask(sessionId: string, question: string) {
  return fetch(`/api/sessions/${sessionId}/ask`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify({ question }),
  }).then((r) => check<{ ok: boolean }>(r))
}

/** 请求停止当前这一轮分析。
 *
 * 注意是"请求" —— Agent 在下一步的间隙才会退出，不是立刻。
 * 这是刻意的折中：真正的中断要杀线程，代价大得多。
 */
export function stopAnalysis(sessionId: string) {
  return fetch(`/api/sessions/${sessionId}/stop`, { method: 'POST' }).then((r) =>
    check<{ ok: boolean }>(r),
  )
}

/** 事件流地址。
 *
 * after = 从哪个 seq 之后开始推。
 * **新提一个问题时必须带上它**，否则服务端会把整个会话的历史重放一遍，
 * 而重放遇到历史里那条 answer 就会立刻关闭流 —— 结果就是：
 * 你问了新问题，看到的却是上一次的回答。
 */
export const streamUrl = (sid: string, after = 0) =>
  `/api/sessions/${sid}/stream?after=${after}`

export const chartUrl = (id: string) => `/api/charts/${id}`
