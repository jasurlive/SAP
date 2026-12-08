// pages form a tree (page.parent = slug of the page it sits inside), as deep as needed. The server sends them
// in menu order; these helpers keep that order among siblings. A page whose parent isn't in the list (an
// unpublished parent, for non-admins) shows at the top level.

type Treeable = { slug: string; parent: string | null; module?: string }

export type PageNode<T extends Treeable> = { page: T; children: PageNode<T>[]; depth: number }

export function buildTree<T extends Treeable>(pages: T[]): PageNode<T>[] {
  const nodes = new Map(pages.map((p) => [p.slug, { page: p, children: [] as PageNode<T>[], depth: 0 }]))
  const roots: PageNode<T>[] = []
  for (const page of pages) {
    const node = nodes.get(page.slug)!
    const parent = page.parent ? nodes.get(page.parent) : undefined
    if (parent && !isAncestor(nodes, page.slug, parent)) parent.children.push(node)
    else roots.push(node)
  }
  const setDepth = (list: PageNode<T>[], depth: number) =>
    list.forEach((n) => {
      n.depth = depth
      setDepth(n.children, depth + 1)
    })
  setDepth(roots, 0)
  return roots
}

// guards against a loop in the data (the server refuses them, but never hang the browser)
function isAncestor<T extends Treeable>(nodes: Map<string, PageNode<T>>, slug: string, node: PageNode<T>) {
  const seen = new Set<string>()
  let current: PageNode<T> | undefined = node
  while (current && !seen.has(current.page.slug)) {
    if (current.page.slug === slug) return true
    seen.add(current.page.slug)
    current = current.page.parent ? nodes.get(current.page.parent) : undefined
  }
  return false
}

// top-level pages grouped by module, in order of their first page (as the sidebar shows them)
export function groupByModule<T extends Treeable>(roots: PageNode<T>[]): { module: string; nodes: PageNode<T>[] }[] {
  const groups: { module: string; nodes: PageNode<T>[] }[] = []
  for (const node of roots) {
    const module = node.page.module ?? ''
    const group = groups.find((g) => g.module === module)
    if (group) group.nodes.push(node)
    else groups.push({ module, nodes: [node] })
  }
  return groups
}

// depth-first: every page after its parent, siblings in order
export function flatten<T extends Treeable>(nodes: PageNode<T>[]): PageNode<T>[] {
  return nodes.flatMap((n) => [n, ...flatten(n.children)])
}

// the slugs of a page and every page below it
export function subtreeSlugs<T extends Treeable>(pages: T[], slug: string): Set<string> {
  const out = new Set([slug])
  let grew = true
  while (grew) {
    grew = false
    for (const p of pages) {
      if (p.parent && out.has(p.parent) && !out.has(p.slug)) {
        out.add(p.slug)
        grew = true
      }
    }
  }
  return out
}

// the slugs of the pages above `slug`, parent first
export function ancestorSlugs<T extends Treeable>(pages: T[], slug: string): string[] {
  const bySlug = new Map(pages.map((p) => [p.slug, p]))
  const out: string[] = []
  let current = bySlug.get(slug)?.parent
  while (current && !out.includes(current) && bySlug.has(current)) {
    out.push(current)
    current = bySlug.get(current)!.parent
  }
  return out
}
