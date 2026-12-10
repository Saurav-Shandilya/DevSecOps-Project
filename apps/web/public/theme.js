try {
  if (localStorage.getItem('devsecops-theme') === 'dark') {
    document.documentElement.classList.add('dark')
  }
} catch {
  // The account preference will load after sign-in.
}
