/* The short address. Everything goes to the door, which does the work. */
export default { fetch: (request, env) => env.DOOR.fetch(request) };
