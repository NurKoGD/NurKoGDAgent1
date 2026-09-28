// 结论气泡里的 Markdown 渲染。
//
// 模型输出的是 Markdown（`## 结论`、`**粗体**`、`| 表格 |`），
// 而原来用 whitespace-pre-wrap 当纯文本渲染 —— 那些符号全成了字面量。
//
// 为什么单独一个组件而不是直接写在 ChatPanel 里：
//   ① 换行、表格、链接都有各自的处理，塞进 ChatPanel 会把那个文件搞乱
//   ② 以后「思考」那一行如果也要渲染 Markdown，直接复用
//
// ⚠️ 安全：react-markdown **默认不渲染原始 HTML** —— 模型就算输出
//    <script> 也只是当文本显示。**不要**为了"支持更多语法"去加 rehype-raw，
//    那等于把模型输出当代码执行。
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** react-markdown 会往 components 里传一个 node，不能透传给 DOM。 */
type WithNode<T> = T & { node?: unknown }

function Table({ node, ...rest }: WithNode<React.ComponentProps<'table'>>) {
  void node
  // 套一层横向滚动容器：模型经常输出 4-6 列的表格，
  // 窄屏下不套的话会把气泡撑破（或者被裁掉看不全）。
  return (
    <div className="md-table-wrap">
      <table {...rest} />
    </div>
  )
}

function Link({ node, ...rest }: WithNode<React.ComponentProps<'a'>>) {
  void node
  return <a {...rest} target="_blank" rel="noreferrer" />
}

export default function Markdown({ children }: { children: string }) {
  return (
    <div className="md-body">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{ table: Table, a: Link }}
      >
        {children}
      </ReactMarkdown>
    </div>
  )
}
