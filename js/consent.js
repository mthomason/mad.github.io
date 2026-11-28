/**
 * Analytics consent banner.
 *
 * The inline tag in _includes/analytics.html sets the Consent Mode default and
 * exposes MAD_ANALYTICS_CONSENT: analytics is granted outside the EEA, the UK,
 * and Switzerland, and denied inside them until the visitor accepts. This file
 * shows the Accept/Decline banner only inside those regions and only while no
 * choice is stored. A choice is remembered in localStorage.
 */
(function () {
	var KEY = 'mad-analytics-consent';
	var state = window.MAD_ANALYTICS_CONSENT;

	// The inline default did not run (or was blocked); do not show a banner.
	if (!state || typeof state.requiresConsent !== 'boolean') {
		return;
	}
	if (state.stored === 'granted' || state.stored === 'denied') {
		return;
	}
	if (!state.requiresConsent) {
		return;
	}

	function showBanner() {
		var banner = document.getElementById('analytics-consent');
		if (!banner) {
			return;
		}

		banner.hidden = false;
		banner.addEventListener('click', function (event) {
			var button = event.target.closest('[data-consent]');
			if (!button) {
				return;
			}
			var value = button.getAttribute('data-consent');
			try {
				window.localStorage.setItem(KEY, value);
			} catch (e) {}
			if (typeof window.gtag === 'function') {
				window.gtag('consent', 'update', { 'analytics_storage': value });
			}
			banner.hidden = true;
		});
	}

	if (document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', showBanner);
	} else {
		showBanner();
	}
})();
