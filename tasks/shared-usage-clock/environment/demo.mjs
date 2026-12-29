import { Lab } from './shell.mjs'
import { mount } from './panels.mjs'

const lab = new Lab()
const panel = id => mount(lab.shell, id, s => console.log(id, 'reports', s.revision))
panel('eDP-1')
const hdmi = panel('HDMI-A-1')
panel('DP-2')
lab.finish('first')
lab.advance(30)
hdmi.close()
panel('HDMI-A-1')
console.log('Collector starts by t=30', lab.starts)
