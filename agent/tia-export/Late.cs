using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.ExceptionServices;

namespace TiaExport
{
    /// <summary>
    /// Calls TIA Openness by name (ADR 0005). Siemens doesn't let its assembly be
    /// passed on, so this builds without it and works with whichever version the
    /// PC has.
    /// </summary>
    internal static class Late
    {
        private const BindingFlags Declared =
            BindingFlags.Public | BindingFlags.Instance | BindingFlags.DeclaredOnly;

        /// <summary>The value of a property; throws if there is no such property.</summary>
        public static object Get(object target, string name)
        {
            // Nearest declaration first: Openness hides some base properties with `new`.
            var property = Types(target).Select(t => t.GetProperty(name, Declared)).FirstOrDefault(p => p != null)
                ?? throw new MissingMemberException(target.GetType().FullName, name);
            return Invoke(() => property.GetValue(target, null));
        }

        public static bool Has(object target, string name) =>
            Types(target).Any(t => t.GetProperty(name, Declared) != null);

        /// <summary>The value of a property, or null where this kind of object or TIA version lacks it.</summary>
        public static object TryGet(object target, string name) => Has(target, name) ? Get(target, name) : null;

        public static IEnumerable<object> List(object target, string name) => ((IEnumerable)Get(target, name)).Cast<object>();

        public static object Call(object target, string name, params object[] args)
        {
            var method = Types(target).SelectMany(t => t.GetMethods(Declared)).FirstOrDefault(m =>
                    m.Name == name && !m.IsGenericMethod && Accepts(m.GetParameters(), args))
                ?? throw new MissingMethodException(target.GetType().FullName, name);
            return Invoke(() => method.Invoke(target, args));
        }

        public static object New(Type type, params object[] args) => Invoke(() => Activator.CreateInstance(type, args));

        /// <summary>target.GetService&lt;type&gt;(); null if the object has none.</summary>
        public static object Service(object target, Type service)
        {
            var method = Types(target).SelectMany(t => t.GetMethods(Declared)).FirstOrDefault(m =>
                m.Name == "GetService" && m.IsGenericMethodDefinition && m.GetParameters().Length == 0);
            return method == null ? null : Invoke(() => method.MakeGenericMethod(service).Invoke(target, null));
        }

        /// <summary>The object's class, its base classes, then its interfaces (for explicit members).</summary>
        private static IEnumerable<Type> Types(object target)
        {
            for (var type = target.GetType(); type != null; type = type.BaseType) yield return type;
            foreach (var type in target.GetType().GetInterfaces()) yield return type;
        }

        private static bool Accepts(ParameterInfo[] parameters, object[] args) =>
            parameters.Length == args.Length
            && parameters.Zip(args, (p, a) => p.ParameterType.IsInstanceOfType(a)).All(ok => ok);

        private static object Invoke(Func<object> call)
        {
            try { return call(); }
            catch (TargetInvocationException e) when (e.InnerException != null)
            {
                ExceptionDispatchInfo.Capture(e.InnerException).Throw();
                throw;
            }
        }
    }
}
