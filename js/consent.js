/**
 * Analytics consent banner.
 *
 * The inline tag in _includes/analytics.html sets the Consent Mode default and
 * exposes MAD_ANALYTICS_CONSENT: analytics is granted outside the EEA, the UK,
 * and Switzerland, and denied inside them until the visitor accepts. This file
 * shows the banner automatically only inside those regions and only while no
 * choice is stored. The footer's Cookie settings control clears the stored
 * choice and shows the same banner on demand, wherever the visitor is.
 */
(function () {
	var KEY = 'mad-analytics-consent';
	var state = window.MAD_ANALYTICS_CONSENT;
	var banner = document.getElementById('analytics-consent');
	var settings = document.querySelector('[data-cookie-settings]');
	var returnFocus = null;

	if (!banner) {
		return;
	}

	function openBanner(focus) {
		banner.hidden = false;
		if (focus) {
			var first = banner.querySelector('button');
			if (first) {
				first.focus();
			}
		}
	}

	function choose(value) {
		try {
			window.localStorage.setItem(KEY, value);
		} catch (e) {}
		if (typeof window.gtag === 'function') {
			window.gtag('consent', 'update', { 'analytics_storage': value });
		}
		banner.hidden = true;
		if (returnFocus) {
			returnFocus.focus();
			returnFocus = null;
		}
	}

	banner.addEventListener('click', function (event) {
		var button = event.target.closest('[data-consent]');
		if (!button) {
			return;
		}
		choose(button.getAttribute('data-consent'));
	});

	if (settings) {
		settings.addEventListener('click', function (event) {
			event.preventDefault();
			try {
				window.localStorage.removeItem(KEY);
			} catch (e) {}
			returnFocus = settings;
			openBanner(true);
		});
	}

	// The automatic prompt is limited to the consent regions. A stored choice,
	// or a region that does not require consent, leaves the banner hidden.
	if (!state || typeof state.requiresConsent !== 'boolean') {
		return;
	}
	if (state.stored === 'granted' || state.stored === 'denied') {
		return;
	}
	if (!state.requiresConsent) {
		return;
	}
	openBanner(false);
})();
