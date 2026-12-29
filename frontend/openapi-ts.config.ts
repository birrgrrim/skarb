import { defineConfig } from '@hey-api/openapi-ts';

export default defineConfig({
	input: './openapi.json',
	// tsconfig.json extends a virtual path that only SvelteKit resolves.
	output: { path: './src/lib/api', tsConfigPath: null },
	plugins: [
		'@hey-api/typescript',
		'@hey-api/sdk',
		// The API is always served from the same origin as the page.
		{ name: '@hey-api/client-fetch', baseUrl: false }
	]
});
