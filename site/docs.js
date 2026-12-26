for (const code of document.querySelectorAll('pre > code')) {
  const button = document.createElement('button')
  button.textContent = 'Copy'
  button.type = 'button'
  button.setAttribute('aria-live', 'polite')
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(code.textContent.trimEnd())
      button.textContent = 'Copied'
    } catch {
      const selection = window.getSelection()
      selection.selectAllChildren(code)
      button.textContent = 'Copy manually'
    }
    setTimeout(() => { button.textContent = 'Copy' }, 2400)
  }
  code.before(button)
}

const search = document.querySelector('#search')
if (search) {
  const methods = [...document.querySelectorAll('details')]
  const labels = methods.map(item => item.querySelector('summary').textContent.toLowerCase())
  function filter() {
    const words = search.value.toLowerCase().trim().split(/\s+/)
    let visible = 0
    methods.forEach((method, i) => {
      method.hidden = !words.every(word => labels[i].includes(word))
      if (!method.hidden) visible++
    })
    document.querySelector('#count').textContent = visible
      ? `${visible} of ${methods.length} methods`
      : 'No matches. Try a shorter name or clear the filter.'
  }
  search.oninput = filter
  filter()
  function reveal() {
    const method = document.getElementById(location.hash.slice(1))
    if (method?.tagName === 'DETAILS') {
      search.value = ''
      filter()
      method.open = true
      method.scrollIntoView()
    }
  }
  window.addEventListener('hashchange', reveal)
  reveal()
}
