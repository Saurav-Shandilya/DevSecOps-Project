import { DiffEditor, Editor, loader } from '@monaco-editor/react'
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api'
import 'monaco-editor/esm/vs/editor/editor.all'
import 'monaco-editor/esm/vs/basic-languages/yaml/yaml.contribution'
import LocalEditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker'

Object.assign(globalThis, { MonacoEnvironment: { getWorker: () => new LocalEditorWorker() } })
loader.config({ monaco })
const options = { minimap: { enabled: false }, automaticLayout: true, fontFamily: '"JetBrains Mono Variable", monospace',
  fontSize: 12, scrollBeyondLastLine: false, wordWrap: 'on' as const, tabSize: 2 }

export function YamlEditor({ value, onChange, dark }: { value: string; onChange: (content: string) => void; dark: boolean }) {
  return <Editor height="300px" theme={dark ? 'vs-dark' : 'vs'} language="yaml" value={value}
    onChange={content => onChange(content ?? '')} options={options} />
}

export function VersionDiff({ original, modified, dark }: { original: string; modified: string; dark: boolean }) {
  return <DiffEditor height="330px" theme={dark ? 'vs-dark' : 'vs'} language="json" original={original} modified={modified}
    options={{ ...options, readOnly: true, renderSideBySide: false }} />
}

export function RemediationDiff({ original, modified, path, dark, sideBySide }: {
  original: string; modified: string; path: string; dark: boolean; sideBySide: boolean
}) {
  const language = path.endsWith('.json') ? 'json' : path.endsWith('.js') ? 'javascript' : 'plaintext'
  return <DiffEditor height="390px" theme={dark ? 'vs-dark' : 'vs'} language={language} original={original} modified={modified}
    options={{ ...options, readOnly: true, originalEditable: false, renderSideBySide: sideBySide,
      renderSideBySideInlineBreakpoint: 550, ariaLabel: 'Remediation patch diff' }} />
}
