import { Check, Copy } from 'lucide-react'
import {
  isValidElement,
  memo,
  useMemo,
  useState,
  type ComponentProps,
  type ReactNode,
} from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import rehypeHighlight from 'rehype-highlight'
import remarkGfm from 'remark-gfm'
import { cn } from '@/lib/utils'

export interface MarkdownMessageProps {
  content: string
  isStreaming?: boolean
  className?: string
}

/**
 * Auto-closes any half-open triple-backtick (or tilde) fenced code block
 * during live streaming so Markdown rendering stays stable without layout flicker.
 */
export function closeOpenCodeFences(markdown: string): string {
  if (!markdown) return ''

  const lines = markdown.split(/\r?\n/)
  let activeFenceChar: '`' | '~' | null = null
  let activeFenceLength = 0

  for (const line of lines) {
    const trimmed = line.trimStart()
    if (activeFenceChar === null) {
      const openMatch = /^(`{3,}|~{3,})/.exec(trimmed)
      if (openMatch) {
        const marker = openMatch[1]
        const char = marker[0] as '`' | '~'
        // Per CommonMark, backtick fence info strings cannot contain backticks
        const infoString = trimmed.slice(marker.length)
        if (char === '`' && infoString.includes('`')) {
          continue
        }
        activeFenceChar = char
        activeFenceLength = marker.length
      }
    } else {
      const closePattern = new RegExp(
        `^${activeFenceChar}{${activeFenceLength},}\\s*$`,
      )
      if (closePattern.test(trimmed)) {
        activeFenceChar = null
        activeFenceLength = 0
      }
    }
  }

  if (activeFenceChar !== null) {
    const closingFence = activeFenceChar.repeat(activeFenceLength)
    const needsNewline = !markdown.endsWith('\n')
    return `${markdown}${needsNewline ? '\n' : ''}${closingFence}`
  }

  return markdown
}

function sanitizeHref(href?: string): string | undefined {
  if (!href) return undefined
  const trimmed = href.trim()
  if (
    trimmed.startsWith('http://') ||
    trimmed.startsWith('https://') ||
    trimmed.startsWith('mailto:') ||
    trimmed.startsWith('/') ||
    trimmed.startsWith('#')
  ) {
    return trimmed
  }
  return undefined
}

function extractTextFromNode(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') {
    return String(node)
  }
  if (Array.isArray(node)) {
    return node.map(extractTextFromNode).join('')
  }
  if (isValidElement<{ children?: ReactNode }>(node)) {
    return extractTextFromNode(node.props.children)
  }
  return ''
}

interface CodeBlockProps {
  language?: string
  rawCode: string
  children: ReactNode
}

function CodeBlock({ language, rawCode, children }: CodeBlockProps) {
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    if (!rawCode) return
    try {
      await navigator.clipboard.writeText(rawCode)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // Clipboard API may be unavailable in insecure contexts
    }
  }

  return (
    <div className="my-3 overflow-hidden rounded-lg border border-border bg-muted/60">
      <div className="flex items-center justify-between border-b border-border bg-muted/80 px-3 py-1.5 text-xs text-muted-foreground">
        <span className="font-mono lowercase">{language || 'code'}</span>
        <button
          type="button"
          onClick={handleCopy}
          aria-label={copied ? 'Copied code' : 'Copy code'}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground"
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5 text-primary" />
              <span>Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 text-sm leading-relaxed">
        {children}
      </pre>
    </div>
  )
}

const markdownComponents: Components = {
  pre({ children }) {
    let language: string | undefined
    if (isValidElement<{ className?: string; children?: ReactNode }>(children)) {
      const match = /language-([\w-]+)/.exec(children.props.className ?? '')
      language = match?.[1]
    }
    const rawCode = extractTextFromNode(children).replace(/\n$/, '')
    return (
      <CodeBlock language={language} rawCode={rawCode}>
        {children}
      </CodeBlock>
    )
  },
  code({ className, children, ...props }) {
    const isBlockCode =
      typeof className === 'string' &&
      (className.includes('language-') || className.includes('hljs'))

    if (isBlockCode) {
      return (
        <code className={cn('font-mono text-sm', className)} {...props}>
          {children}
        </code>
      )
    }

    return (
      <code
        className={cn(
          'rounded bg-muted px-1.5 py-0.5 font-mono text-[0.875em] text-foreground',
          className,
        )}
        {...props}
      >
        {children}
      </code>
    )
  },
  a({ href, children, ...props }) {
    const safeHref = sanitizeHref(href)
    if (!safeHref) {
      return <span>{children}</span>
    }
    const isExternal =
      safeHref.startsWith('http://') || safeHref.startsWith('https://')
    return (
      <a
        href={safeHref}
        target={isExternal ? '_blank' : undefined}
        rel={isExternal ? 'noopener noreferrer' : undefined}
        className="font-medium text-primary underline underline-offset-4 transition-opacity hover:opacity-80"
        {...props}
      >
        {children}
      </a>
    )
  },
  p({ children }) {
    return <p className="mb-3 leading-relaxed last:mb-0">{children}</p>
  },
  ul({ children }) {
    return (
      <ul className="mb-3 list-disc space-y-1 pl-6 last:mb-0">{children}</ul>
    )
  },
  ol({ children }) {
    return (
      <ol className="mb-3 list-decimal space-y-1 pl-6 last:mb-0">{children}</ol>
    )
  },
  li({ children }) {
    return <li className="leading-relaxed">{children}</li>
  },
  h1({ children }) {
    return (
      <h1 className="mb-3 mt-5 text-xl font-semibold tracking-tight first:mt-0">
        {children}
      </h1>
    )
  },
  h2({ children }) {
    return (
      <h2 className="mb-2.5 mt-4 text-lg font-semibold tracking-tight first:mt-0">
        {children}
      </h2>
    )
  },
  h3({ children }) {
    return (
      <h3 className="mb-2 mt-3.5 text-base font-semibold tracking-tight first:mt-0">
        {children}
      </h3>
    )
  },
  blockquote({ children }) {
    return (
      <blockquote className="my-3 border-l-2 border-primary/50 pl-3.5 italic text-muted-foreground">
        {children}
      </blockquote>
    )
  },
  hr() {
    return <hr className="my-4 border-border" />
  },
  table({ children }) {
    return (
      <div className="my-3 overflow-x-auto rounded-lg border border-border">
        <table className="w-full border-collapse text-sm">{children}</table>
      </div>
    )
  },
  thead({ children }) {
    return <thead className="bg-muted/70 text-left">{children}</thead>
  },
  th({ children }) {
    return (
      <th className="border-b border-border px-3 py-2 font-semibold">
        {children}
      </th>
    )
  },
  td({ children }) {
    return <td className="border-b border-border px-3 py-2">{children}</td>
  },
}

const remarkPlugins: ComponentProps<typeof ReactMarkdown>['remarkPlugins'] = [
  remarkGfm,
]
const rehypePlugins: ComponentProps<typeof ReactMarkdown>['rehypePlugins'] = [
  [rehypeHighlight, { detect: true, ignoreMissing: true }],
]

export const MarkdownMessage = memo(function MarkdownMessage({
  content,
  isStreaming = false,
  className,
}: MarkdownMessageProps) {
  const safeContent = useMemo(
    () => closeOpenCodeFences(content),
    [content],
  )

  return (
    <div
      data-streaming={isStreaming ? 'true' : undefined}
      className={cn(
        'prose-sm max-w-none break-words text-foreground',
        className,
      )}
    >
      <ReactMarkdown
        remarkPlugins={remarkPlugins}
        rehypePlugins={rehypePlugins}
        components={markdownComponents}
      >
        {safeContent}
      </ReactMarkdown>
    </div>
  )
})

export default MarkdownMessage
