import { Queue } from "./Queue";

export function App() {
  return (
    <>
      <header className="masthead">
        <div>
          <h1>UnderCover</h1>
          <p className="tagline">Claims desk</p>
        </div>
        <nav aria-label="Main">
          <a href="#/">Queue</a>
        </nav>
      </header>
      <main>
        <Queue />
      </main>
    </>
  );
}
