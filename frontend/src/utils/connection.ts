const THIS_COMPUTER = ['localhost', '127.0.0.1', '[::1]']

/** Whether nobody between the browser and TableSleuth can read along. */
export function isPrivate({ protocol, hostname }: Pick<Location, 'protocol' | 'hostname'>) {
  return protocol === 'https:' || THIS_COMPUTER.includes(hostname)
}
