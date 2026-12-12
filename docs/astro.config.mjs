// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import starlightLinksValidator from 'starlight-links-validator';

// https://astro.build/config
export default defineConfig({
	site: 'https://imbus.github.io',
	base: '/robotframework-jsonrpcremote',
	integrations: [
		starlight({
			title: 'JsonRpcRemote',
			logo: {
				light: './src/assets/logo/icon.svg',
				dark: './src/assets/logo/icon-dark.svg',
			},
			social: [
				{
					icon: 'github',
					label: 'GitHub',
					href: 'https://github.com/imbus/robotframework-jsonrpcremote',
				},
			],
			plugins: [starlightLinksValidator()],
			routeMiddleware: './src/routeData.ts',
			sidebar: [
				{
					label: 'Getting started',
					items: ['getting-started', 'why-jsonrpcremote', 'roadmap'],
				},
				{
					label: 'Guides',
					items: [
						'guides/transports',
						'guides/sessions',
						'guides/values-and-types',
						'guides/failures',
						'guides/log-messages',
						'guides/lost-connections',
						'guides/container',
						'guides/several-libraries',
					],
				},
				{
					label: 'Reference',
					items: ['reference/library', 'reference/server', 'reference/protocol'],
				},
			],
		}),
	],
});
