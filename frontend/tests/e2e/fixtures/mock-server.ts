import { createServer, Server } from 'http';

export function createMockSseServer(payload: string, port = 9001): Server {
  const srv = createServer((req, res) => {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      Connection: 'keep-alive',
    });
    res.write(payload);
    res.end();
  });
  srv.listen(port);
  return srv;
}
