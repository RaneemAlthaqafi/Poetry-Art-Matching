import { Loader2, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { deleteVoice } from '../gift/voice'

/** The sender's delete link (#forget=id.token): removes their recording before it expires on its own. */
export function ForgetView() {
  const [id, token] = location.hash.slice('#forget='.length).split('.')
  const valid = /^[\w-]{22}$/.test(id ?? '') && !!token
  const [state, setState] = useState<'ask' | 'busy' | 'done' | 'error'>(valid ? 'ask' : 'error')

  const forget = async () => {
    setState('busy')
    setState((await deleteVoice(id, token)) ? 'done' : 'error')
  }

  return (
    <div className="grid min-h-screen place-items-center p-8 text-center">
      <div className="max-w-md">
        {state === 'done' ? (
          <>
            <p className="font-poem text-3xl text-paper">حُذف تسجيلك</p>
            <p className="mt-3 text-sm leading-7 text-muted">لم يعد صوتك محفوظاً عندنا. تبقى الرسالة بكلماتها ولوحتها لمن أرسلتها إليه.</p>
          </>
        ) : state === 'error' ? (
          <>
            <p className="font-poem text-3xl text-paper">تعذّر الحذف</p>
            <p className="mt-3 text-sm leading-7 text-muted">لعل الرابط لم يُنسخ كاملاً. وإن كانت مدة الحفظ قد انتهت فقد حُذف التسجيل تلقائياً.</p>
          </>
        ) : (
          <>
            <p className="font-poem text-3xl text-paper">حذف تسجيلك الصوتي</p>
            <p className="mt-3 text-sm leading-7 text-muted">
              سيُحذف صوتك من خادم الموقع الآن، ولن يُسمع في الرسالة بعد ذلك. لا يمكن التراجع عن هذا.
            </p>
            <button onClick={forget} disabled={state === 'busy'} className="btn-gold mt-6">
              {state === 'busy' ? <Loader2 size={16} className="animate-spin" /> : <Trash2 size={16} />} احذفه
            </button>
          </>
        )}
        <a href="/" className="mt-8 block text-xs text-gold/80 hover:text-gold">
          قصيدة ولوحة
        </a>
      </div>
    </div>
  )
}
