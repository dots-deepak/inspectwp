/**
 * Strip attributes that browser extensions inject before React hydrates.
 *
 * THE PROBLEM. Bitdefender's browser extension writes attributes into the markup
 * as the DOM is parsed — `bis_skin_checked` on elements it has styled,
 * `bis_register` on `<body>`. React then hydrates, finds attributes the server
 * never sent, and logs:
 *
 *     A tree hydrated but some attributes of the server rendered HTML didn't
 *     match the client properties.
 *
 * Next.js says as much in its own error text — "It can also happen if the client
 * has a browser extension installed which messes with the HTML before React
 * loaded" — and the attribute names are the extension's, not ours.
 *
 * MATCHED BY PREFIX, NOT BY EXACT NAME, AND THAT IS THE LESSON FROM THE FIRST
 * VERSION. It listed `bis_skin_checked`, `bis_size` and `bis_id`; the extension
 * then wrote `bis_register`, which was not on the list, and the error came back
 * naming a fourth attribute. Enumerating one vendor's attribute names is a list
 * that goes stale every time they add one. A prefix covers the family.
 *
 * WHY `suppressHydrationWarning` DOES NOT FIX IT. That prop suppresses mismatches
 * on the element it is written on, and on nothing below it. `<html>` already
 * carries one, for `next-themes`. These attributes land on `<body>` and on
 * elements inside the metadata boundary Next.js renders — markup this application
 * does not author and cannot annotate.
 *
 * WHY NOT SUPPRESS MORE BROADLY. Because the warning is worth keeping. A genuine
 * hydration mismatch — a date formatted in the visitor's locale, a `Math.random()`
 * in a render, invalid tag nesting — produces the SAME message, and blanket
 * suppression would hide the ones that are our fault along with the one that is
 * not. This removes attributes carrying a known extension's prefix and changes
 * nothing else, so a real mismatch still surfaces.
 *
 * WHY IT RUNS AS THE LAST CHILD OF `<body>`. It has to run after the DOM is parsed
 * — the extension has not written anything yet at `<head>` — and before React
 * hydrates, which happens once the framework bundle executes. The end of the body
 * is the only point that satisfies both.
 *
 * THE OBSERVER IS BOUNDED AND UNFILTERED. Some extensions write late, after their
 * own scripts initialise, so a single sweep misses them. The observer therefore
 * watches all attribute changes rather than a fixed name list — the same reason
 * the sweep matches on prefix — and disconnects after two seconds, long past
 * hydration and short enough that nothing observes the document for the life of
 * the page.
 *
 * IF THIS EVER HIDES A REAL BUG, delete it. Reproducing in a private window with
 * extensions disabled is the check: a mismatch that survives that is ours.
 */

/**
 * Attribute-name prefixes written by extensions rather than by this application.
 *
 * Each is a vendor namespace, not a single attribute — see the note above about
 * why the exact-name version needed a second fix. None of these is a legitimate
 * HTML or React attribute, so matching on the prefix cannot remove anything the
 * application rendered.
 */
const INJECTED_PREFIXES = [
  'bis_', // Bitdefender Anti-tracker / Safepay
  '__processed', // Bitdefender, on processed nodes
  'data-gr-', // Grammarly
  'data-new-gr-', // Grammarly
  'data-lastpass', // LastPass
  'data-1p-', // 1Password
  'data-bitwarden', // Bitwarden
] as const

const CLEANUP = `(function(){try{
var p=${JSON.stringify(INJECTED_PREFIXES)};
function injected(n){for(var i=0;i<p.length;i++){if(n.indexOf(p[i])===0){return true;}}return false;}
function clean(el){
var at=el.attributes;if(!at){return;}
for(var i=at.length-1;i>=0;i--){var n=at[i].name;if(injected(n)){el.removeAttribute(n);}}
}
clean(document.documentElement);
var all=document.documentElement.getElementsByTagName('*');
for(var i=0;i<all.length;i++){clean(all[i]);}
if(typeof MutationObserver==='function'){
var o=new MutationObserver(function(m){
for(var i=0;i<m.length;i++){
var r=m[i];
if(r.type==='attributes'&&r.attributeName&&injected(r.attributeName)){
r.target.removeAttribute(r.attributeName);
}
}
});
o.observe(document.documentElement,{attributes:true,subtree:true});
setTimeout(function(){o.disconnect();},2000);
}
}catch(e){}})();`

/**
 * Render as the LAST child of `<body>`.
 *
 * `dangerouslySetInnerHTML` is the only way to emit an inline script from a server
 * component, and the content is a module-level constant built from a hardcoded
 * list — no value here comes from a request, a user, or the network.
 */
export function ExtensionAttributeCleanup() {
  return <script dangerouslySetInnerHTML={{ __html: CLEANUP }} />
}
