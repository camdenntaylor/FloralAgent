export function BrandHeader() {
  return (
    <header className="site-header">
      <div className="site-header-inner">
        <a href="/" className="wordmark" aria-label="Caroline & Rose Floral Vision Studio home">
          <img src="/brand/caroline-and-rose.jpg" alt="" width={750} height={225} />
        </a>
        <a href="https://carolineandrose.com/" className="site-link">
          Visit floral website <span aria-hidden="true">↗</span>
        </a>
      </div>
    </header>
  );
}
