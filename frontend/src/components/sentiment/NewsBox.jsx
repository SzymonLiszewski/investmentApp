import './NewsBox.css'

// The address comes from an external news API: link only to web pages
const isWebAddress = (link) => /^https?:\/\//i.test(link ?? '');

function NewsBox({ title, link, description }) {
    return (
        // <article> card: high-contrast white surface that lifts off the purple background
        <article className="newsBox">
            <h3 className="newsBoxTitle">{title}</h3>
            {/* description only renders when present, with comfortable line-height (set in CSS) */}
            {description && <p className="newsBoxDescription">{description}</p>}
            {/* link styled as a small, muted "source" line */}
            {isWebAddress(link) && (
                <a href={link} className="newsLink" target="_blank" rel="noopener noreferrer">{link}</a>
            )}
        </article>
    )
}

export default NewsBox;
