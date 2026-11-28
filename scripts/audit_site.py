#!/usr/bin/env python3
# Copyright © 2026 Michael Thomason. SPDX-License-Identifier: MIT
"""Audit the built marketing site with Playwright.

Run with: .venv/bin/python scripts/audit_site.py

Build first (`jekyll build -d _site`) and serve the result, then point this at
it:

	python3 -m http.server 8765 --directory _site
	.venv/bin/python scripts/audit_site.py --base-url http://localhost:8765

For every HTML page at desktop, tablet, and mobile widths it records console
and page errors, failed requests, horizontal overflow, image dimensions and
weights, metadata, headings, landmarks, forms, and axe-core violations.  JSON
goes to `--out`; screenshots go to `--screenshots` (both default under /tmp so
nothing lands in the repository).  axe-core is fetched from a CDN; pass
`--no-axe` to skip it offline.
"""

import argparse
import json
import os
import sys
import time

try:
	from playwright.sync_api import sync_playwright
except ImportError:
	sys.exit("playwright is not installed; see requirements-dev.txt")

VIEWPORTS = {
	"desktop": (1440, 900),
	"tablet": (768, 1024),
	"mobile": (390, 844),
}
AXE_URL = "https://cdnjs.cloudflare.com/ajax/libs/axe-core/4.10.2/axe.min.js"
AXE_RUN_OPTIONS = {
	"runOnly": {
		"type": "tag",
		"values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
	},
	"resultTypes": ["violations"],
}


def discover_pages(site_root):
	"""Return page URLs as (label, path) relative to the site root."""
	pages = []
	for dirpath, dirnames, filenames in os.walk(site_root):
		dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
		for name in sorted(filenames):
			if not name.endswith(".html"):
				continue
			full = os.path.join(dirpath, name)
			relative = os.path.relpath(full, site_root)
			pages.append(relative.replace(os.sep, "/"))
	return pages


def url_for(base_url, relative):
	return base_url.rstrip("/") + "/" + relative


def collect_images(page):
	return page.evaluate(
		"""() => Array.from(document.images).map((img) => {
			const rect = img.getBoundingClientRect();
			const style = getComputedStyle(img);
			const entry = performance.getEntriesByName(img.currentSrc)[0];
			return {
				src: img.getAttribute('src'),
				currentSrc: img.currentSrc,
				alt: img.getAttribute('alt'),
				widthAttr: img.getAttribute('width'),
				heightAttr: img.getAttribute('height'),
				loading: img.getAttribute('loading'),
				decoding: img.getAttribute('decoding'),
				naturalWidth: img.naturalWidth,
				naturalHeight: img.naturalHeight,
				renderedWidth: Math.round(rect.width),
				renderedHeight: Math.round(rect.height),
				objectFit: style.objectFit,
				bytes: entry ? entry.decodedBodySize : null,
			};
		})"""
	)


def collect_structure(page):
	return page.evaluate(
		"""() => {
			const meta = (name) => {
				const el = document.querySelector(`meta[name="${name}"], meta[property="${name}"]`);
				return el ? el.getAttribute('content') : null;
			};
			const link = (rel, attr) => {
				const el = document.querySelector(`link[rel="${rel}"]`);
				return el ? el.getAttribute(attr) : null;
			};
			const headings = Array.from(document.querySelectorAll('h1,h2,h3,h4,h5,h6')).map((h) => ({
				level: Number(h.tagName[1]),
				text: (h.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 120),
			}));
			const ids = Array.from(document.querySelectorAll('[id]')).map((el) => el.id);
			const duplicateIds = ids.filter((id, index) => ids.indexOf(id) !== index);
			const anchors = Array.from(document.querySelectorAll('a[href]')).map((a) => a.getAttribute('href'));
			const imagesWithAlt = Array.from(document.images).filter((img) => img.hasAttribute('alt'));
			const unlabeledImages = Array.from(document.images)
				.filter((img) => !img.hasAttribute('alt'))
				.map((img) => img.getAttribute('src'));
			const formControls = Array.from(document.querySelectorAll('input,select,textarea'))
				.filter((el) => el.type !== 'hidden')
				.map((el) => ({
					name: el.getAttribute('name'),
					id: el.getAttribute('id'),
					hasLabel: !!(el.labels && el.labels.length) || el.hasAttribute('aria-label') || el.hasAttribute('aria-labelledby'),
				}));
			return {
				lang: document.documentElement.getAttribute('lang'),
				title: document.title,
				description: meta('description'),
				canonical: link('canonical', 'href'),
				ogTitle: meta('og:title'),
				ogDescription: meta('og:description'),
				ogImage: meta('og:image'),
				ogUrl: meta('og:url'),
				twitterCard: meta('twitter:card'),
				hreflangs: Array.from(document.querySelectorAll('link[rel="alternate"][hreflang]'))
					.map((el) => ({ lang: el.getAttribute('hreflang'), href: el.getAttribute('href') })),
				landmarks: {
					header: document.querySelectorAll('header').length,
					nav: document.querySelectorAll('nav').length,
					main: document.querySelectorAll('main').length,
					footer: document.querySelectorAll('footer').length,
				},
				skipLink: !!document.querySelector('a[href^="#"]'),
				headings,
				duplicateIds: Array.from(new Set(duplicateIds)),
				anchors,
				imageCount: document.images.length,
				imagesWithAlt: imagesWithAlt.length,
				unlabeledImages,
				formControls,
			};
		}"""
	)


def collect_overflow(page):
	return page.evaluate(
		"""() => {
			const root = document.documentElement;
			const viewport = window.innerWidth;
			const overflowing = [];
			for (const el of document.querySelectorAll('body *')) {
				const rect = el.getBoundingClientRect();
				if (rect.width === 0 || rect.height === 0) continue;
				if (rect.right < 0 || rect.left > viewport) continue;
				if (rect.right > viewport + 1 || rect.left < -1) {
					const style = getComputedStyle(el);
					if (style.position === 'fixed' || style.visibility === 'hidden' || style.display === 'none') continue;
					overflowing.push({
						tag: el.tagName.toLowerCase(),
						className: typeof el.className === 'string' ? el.className : '',
						left: Math.round(rect.left),
						right: Math.round(rect.right),
						width: Math.round(rect.width),
					});
				}
			}
			return {
				scrollWidth: root.scrollWidth,
				clientWidth: root.clientWidth,
				viewport,
				horizontalOverflow: root.scrollWidth > root.clientWidth + 1,
				elements: overflowing.slice(0, 20),
			};
		}"""
	)


def run_axe(page, enabled):
	if not enabled:
		return {"enabled": False}
	try:
		page.add_script_tag(url=AXE_URL)
		result = page.evaluate(
			"""async (options) => {
				const results = await axe.run(document, options);
				return results.violations.map((violation) => ({
					id: violation.id,
					impact: violation.impact,
					help: violation.help,
					nodes: violation.nodes.slice(0, 8).map((node) => node.target.join(' ')),
					nodeCount: violation.nodes.length,
				}));
			}""",
			AXE_RUN_OPTIONS,
		)
		return {"enabled": True, "violations": result}
	except Exception as exc:  # noqa: BLE001 - report, never fail the audit
		return {"enabled": True, "error": str(exc)}


def audit_page(browser, base_url, relative, viewport_name, width, height, axe, screenshots):
	context = browser.new_context(viewport={"width": width, "height": height})
	page = context.new_page()
	page.set_default_timeout(30000)
	console_errors = []
	page_errors = []
	failed_requests = []
	bad_responses = []
	page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
	page.on("pageerror", lambda exc: page_errors.append(str(exc)))
	page.on("requestfailed", lambda req: failed_requests.append({
		"url": req.url, "error": req.failure,
	}))
	page.on("response", lambda response: bad_responses.append({
		"url": response.url, "status": response.status,
	}) if response.status >= 400 else None)

	url = url_for(base_url, relative)
	result = {"page": relative, "viewport": viewport_name, "url": url}
	try:
		page.goto(url, wait_until="domcontentloaded")
		page.wait_for_timeout(400)
		# Load lazy images before measuring and screenshotting.
		page.evaluate(
			"""async () => {
				const step = window.innerHeight;
				for (let y = 0; y < document.body.scrollHeight; y += step) {
					window.scrollTo(0, y);
					await new Promise((resolve) => setTimeout(resolve, 40));
				}
				window.scrollTo(0, 0);
			}"""
		)
		page.wait_for_timeout(300)
		if screenshots:
			os.makedirs(screenshots, exist_ok=True)
			name = relative.replace("/", "__").replace(".html", "")
			page.screenshot(path=os.path.join(screenshots, f"{name}__{viewport_name}.png"), full_page=True)
		result["structure"] = collect_structure(page)
		result["overflow"] = collect_overflow(page)
		result["images"] = collect_images(page)
		result["axe"] = run_axe(page, axe)
	except Exception as exc:  # noqa: BLE001 - keep auditing the rest
		result["error"] = str(exc)
	result["consoleErrors"] = console_errors
	result["pageErrors"] = page_errors
	result["failedRequests"] = failed_requests
	result["badResponses"] = bad_responses
	context.close()
	return result


def summarize(results):
	print(f"Audited {len(results)} page/viewport combinations")
	problems = 0
	for item in results:
		notes = []
		if item.get("error"):
			notes.append(f"load error: {item['error']}")
		if item.get("overflow", {}).get("horizontalOverflow"):
			notes.append("horizontal overflow")
		if item.get("consoleErrors"):
			notes.append(f"{len(item['consoleErrors'])} console errors")
		if item.get("pageErrors"):
			notes.append(f"{len(item['pageErrors'])} page errors")
		if item.get("failedRequests"):
			notes.append(f"{len(item['failedRequests'])} failed requests")
		if item.get("badResponses"):
			notes.append(f"{len(item['badResponses'])} HTTP 4xx/5xx")
		axe = item.get("axe", {})
		if axe.get("violations"):
			notes.append(f"{len(axe['violations'])} axe violations")
		if axe.get("error"):
			notes.append("axe failed")
		if item.get("structure", {}).get("unlabeledImages"):
			notes.append("unlabeled images")
		if item.get("structure", {}).get("duplicateIds"):
			notes.append("duplicate ids")
		if notes:
			problems += 1
			print(f"  {item['page']} @ {item['viewport']}: " + "; ".join(notes))
	if not problems:
		print("  no problems found")


def main(argv=None):
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--base-url", default="http://localhost:8765")
	parser.add_argument("--site", default="_site", help="built site directory")
	parser.add_argument("--out", default="/tmp/mad-site-audit.json")
	parser.add_argument("--screenshots", default="/tmp/mad-site-audit")
	parser.add_argument("--no-axe", action="store_true", help="skip axe-core")
	parser.add_argument("--viewport", choices=sorted(VIEWPORTS), action="append",
		help="limit to one or more viewports (default: all)")
	args = parser.parse_args(argv)

	if not os.path.isdir(args.site):
		parser.error(f"site directory not found: {args.site} (run jekyll build -d {args.site})")
	pages = discover_pages(args.site)
	if not pages:
		parser.error(f"no HTML pages under {args.site}")

	selected = args.viewport or list(VIEWPORTS)
	results = []
	with sync_playwright() as playwright:
		browser = playwright.chromium.launch()
		for relative in pages:
			for viewport_name in selected:
				width, height = VIEWPORTS[viewport_name]
				started = time.time()
				results.append(audit_page(
					browser, args.base_url, relative, viewport_name, width, height,
					axe=not args.no_axe, screenshots=args.screenshots,
				))
				elapsed = time.time() - started
				print(f"  {relative} @ {viewport_name} ({elapsed:.1f}s)")
		browser.close()

	with open(args.out, "w", encoding="utf-8") as handle:
		json.dump(results, handle, indent=2)
	print(f"Wrote {args.out}")
	summarize(results)
	return 0


if __name__ == "__main__":
	sys.exit(main())
