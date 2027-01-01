import {scanner} from './scanner.mjs'

export function deviceClient(request, origin) {
  return {
    ...scanner({request,origin}),
    list: () => request('devices.list',{}),
    edit: (id,{name,roomHint,location}) => request('devices.edit',{id,name,roomHint:roomHint??location})
  }
}
