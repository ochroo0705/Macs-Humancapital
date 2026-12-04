import { copy } from "../copy";
import "./real-screen.css";

// Real, unedited screenshots from the demo database (invented staff), so the page also shows the product itself and
// not only the hand-built mockups. Static; no script. Dark tone like its neighbours. A "wide" screen (a table) gets the
// full width under its text, because shrunk to half a column its text would be unreadable; the others sit beside theirs.
const IMAGES: Record<string, { src: string; width: number; height: number }> = {
  order: { src: new URL("../assets/order-detail.png", import.meta.url).href, width: 1344, height: 1200 },
  staff: { src: new URL("../assets/staff-list.png", import.meta.url).href, width: 1920, height: 1095 },
  mine: { src: new URL("../assets/my-page.png", import.meta.url).href, width: 960, height: 720 },
};

export function RealScreen() {
  const c = copy.realScreen;
  return (
    <section id="real-screen" data-tone="dark" className="w-real">
      <div className="w-container">
        <h2 className="w-real-title">{c.title}</h2>
        <p className="w-real-lead">
          {c.lead} <span className="w-real-note">{c.note}</span>
        </p>
        {c.items.map((item, index) => {
          const image = IMAGES[item.key];
          const classes = ["w-real-item"];
          if (item.wide) {
            classes.push("w-real-item--wide");
          } else if (index % 2 === 1) {
            classes.push("w-real-item--flip");
          }
          return (
            <div key={item.key} className={classes.join(" ")}>
              <div className="w-real-text">
                <h3 className="w-real-item-title">{item.title}</h3>
                <p className="w-real-item-text">{item.text}</p>
              </div>
              <img
                className="w-real-img"
                src={image.src}
                alt={item.alt}
                width={image.width}
                height={image.height}
                loading="lazy"
              />
            </div>
          );
        })}
      </div>
    </section>
  );
}
