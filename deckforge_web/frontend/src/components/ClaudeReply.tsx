import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

const PLUGINS = [remarkGfm]
// A reply could point an image anywhere, and the browser would load it unasked.
const BLOCKED = ['img']

const COMPONENTS: Components = {
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  ),
  table: ({ children }) => (
    <div className="claude-reply-table">
      <table>{children}</table>
    </div>
  ),
}

export default function ClaudeReply({ text }: { text: string }) {
  return (
    <div className="claude-reply">
      <Markdown remarkPlugins={PLUGINS} disallowedElements={BLOCKED} components={COMPONENTS}>
        {text}
      </Markdown>
    </div>
  )
}
